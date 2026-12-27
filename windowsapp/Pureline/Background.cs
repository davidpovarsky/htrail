using System.IO;
using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text;
using System.Text.Json;

namespace Pureline;

/// <summary>What the window asks of the service: one line each way.</summary>
public sealed record Request(string Action, string? Code = null, string? App = null);

public static class Pipe
{
    public const string Name = "Pureline.Control";
    const int MaximumLine = 4096, MaximumAnswer = 262144;  // the list of apps is long; what callers send is not

    public static NamedPipeServerStream Listen(bool first)
    {
        var security = new PipeSecurity();
        security.AddAccessRule(new(new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null), PipeAccessRights.FullControl, AccessControlType.Allow));
        // People signed in to this PC, never other computers.
        security.AddAccessRule(new(new SecurityIdentifier(WellKnownSidType.NetworkSid, null), PipeAccessRights.FullControl, AccessControlType.Deny));
        security.AddAccessRule(new(new SecurityIdentifier(WellKnownSidType.InteractiveSid, null), PipeAccessRights.ReadWrite, AccessControlType.Allow));
        // FirstPipeInstance: another program that took the name earlier must not receive the codes.
        return NamedPipeServerStreamAcl.Create(Name, PipeDirection.InOut, NamedPipeServerStream.MaxAllowedServerInstances,
            PipeTransmissionMode.Byte, PipeOptions.Asynchronous | (first ? PipeOptions.FirstPipeInstance : 0), 0, 0, security);
    }

    /// <summary>Null when the service does not answer.</summary>
    public static Task<State?> Ask(Request request) => Ask<State>(request);

    public static async Task<T?> Ask<T>(Request request) where T : class
    {
        try
        {
            using var pipe = new NamedPipeClientStream(".", Name, PipeDirection.InOut, PipeOptions.Asynchronous, TokenImpersonationLevel.Identification);
            using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(90));
            await pipe.ConnectAsync(3000, limit.Token);
            await Write(pipe, request, limit.Token);
            return JsonSerializer.Deserialize<T>(await Read(pipe, limit.Token, MaximumAnswer));
        }
        catch (Exception error) when (error is IOException or System.TimeoutException or OperationCanceledException or UnauthorizedAccessException or JsonException) { return null; }
    }

    public static async Task Write<T>(Stream pipe, T value, CancellationToken stop)
    {
        await pipe.WriteAsync(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(value) + "\n"), stop);
        await pipe.FlushAsync(stop);
    }

    public static async Task<string> Read(Stream pipe, CancellationToken stop, int maximum = MaximumLine)
    {
        var (line, one) = (new List<byte>(), new byte[1]);
        while (await pipe.ReadAsync(one, stop) == 1 && one[0] != '\n')
            if (line.Count < maximum) line.Add(one[0]); else throw new IOException("line too long");
        return Encoding.UTF8.GetString([.. line]);
    }
}

public sealed class BackgroundService : ServiceBase
{
    public const string Id = "PurelineService";
    readonly CancellationTokenSource stop = new();

    public BackgroundService() => ServiceName = Id;

    protected override void OnStart(string[] args)
    {
        Store.Prepare();
#if DEBUG
        if (File.Exists(Path.Combine(AppContext.BaseDirectory, "broken-for-test"))) throw new InvalidOperationException("broken for the test");
#endif
        var device = new Device(new WireGuardTunnel(), new Certificates(), new Vault(), JoinClient.Configured, Health.Ready, Outside.Last, ServicePermissions.Apply);
        ServicePermissions.Apply(device.Locked);
        _ = Task.Run(() => Watch(device, stop.Token));
        _ = Task.Run(() => Serve(device, stop.Token));
        _ = Task.Run(() => Update.Watch(stop.Token));
        _ = Task.Run(() => Revocations.Watch(new Vault(), new Certificates(), stop.Token));
        _ = Task.Run(Setup.RemoveOldVersions);
    }

    // The tunnel is a service of its own, so filtering goes on when this one restarts.
    protected override void OnStop() => stop.Cancel();

    static async Task Watch(Device device, CancellationToken stop)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(3));
        while (await timer.WaitForNextTickAsync(stop))
            try { await device.Refresh(); } catch (Exception error) { Log.Write(error); }
    }

    static async Task Serve(Device device, CancellationToken stop)
    {
        for (var first = true; !stop.IsCancellationRequested; first = false)
        {
            try
            {
                var pipe = Pipe.Listen(first);
                await pipe.WaitForConnectionAsync(stop);
                _ = Answer(device, pipe, stop);
            }
            catch (Exception error) when (error is not OperationCanceledException) { Log.Write(error); await Task.Delay(1000, stop); }
        }
    }

    static async Task Answer(Device device, NamedPipeServerStream pipe, CancellationToken stop)
    {
        using (pipe)
        using (var limit = CancellationTokenSource.CreateLinkedTokenSource(stop))
            try
            {
                limit.CancelAfter(TimeSpan.FromSeconds(5));  // a silent caller must not hold a place
                var request = JsonSerializer.Deserialize<Request>(await Pipe.Read(pipe, limit.Token));
                if (request?.Action == "install")
                {
                    var admin = false;
                    pipe.RunAsClient(() =>
                    {
                        using var client = WindowsIdentity.GetCurrent(ifImpersonating: true);
                        admin = client != null && new WindowsPrincipal(client).IsInRole(WindowsBuiltInRole.Administrator);
                    });
                    var accepted = admin && await Update.FromInstaller(request.Code, stop);
                    await Pipe.Write(pipe, accepted ? "accepted" : "refused", stop);
                    return;
                }
                if (request?.Action is "apps" or "choose")
                {
                    await Pipe.Write(pipe, request.Action == "apps" ? await device.Apps() : await device.Choose(request.App ?? "", request.Code ?? ""), stop);
                    return;
                }
                await (request?.Action switch
                {
                    "join" => device.Join(request.Code ?? "", Environment.MachineName),
                    "trust" => device.Trust(),
                    "on" => device.TurnOn(),
                    "off" => device.TurnOff(),
                    "leave" => device.Leave(),
                    "lock" => device.SetLock(request.Code ?? ""),
                    "unlock" => device.Unlock(request.Code ?? ""),
                    _ => Task.CompletedTask,
                });
                limit.CancelAfter(TimeSpan.FromSeconds(5));
                await Pipe.Write(pipe, device.State, stop);
            }
            catch (Exception error) when (error is IOException or JsonException or OperationCanceledException) { }
            catch (Exception error) { Log.Write(error); }
    }
}
