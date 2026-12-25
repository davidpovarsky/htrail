using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text.Json;

namespace Pureline;

/// <summary>Files only Windows itself and administrators can open.</summary>
public static class Store
{
    public static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Pureline");

    public static string Prepare()
    {
        var security = new DirectorySecurity();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        foreach (var who in new[] { WellKnownSidType.LocalSystemSid, WellKnownSidType.BuiltinAdministratorsSid })
            security.AddAccessRule(new(new SecurityIdentifier(who, null), FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        security.SetOwner(new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null));
        var folder = new DirectoryInfo(Folder);
        // Anyone may create folders in ProgramData, so one made earlier by somebody else is taken over, not trusted.
        if (folder.Exists) folder.SetAccessControl(security); else folder.Create(security);
        return Folder;
    }

    public static void Write(string path, byte[] data)
    {
        File.WriteAllBytes(path + ".new", data);
        File.Move(path + ".new", path, overwrite: true);
    }
}

public sealed class Vault : IVault
{
    static readonly string Member = Path.Combine(Store.Folder, "membership.bin"), LockFile = Path.Combine(Store.Folder, "lock.bin");

    public Membership? Load() => Read<Membership>(Member);
    public void Save(Membership? value) => Write(Member, value);
    public CodeLock? LoadLock() => Read<CodeLock>(LockFile);
    public void SaveLock(CodeLock? value) => Write(LockFile, value);

    static T? Read<T>(string path) where T : class
    {
        if (!File.Exists(path)) return null;
        try { return JsonSerializer.Deserialize<T>(ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.LocalMachine)); }
        catch (Exception error) when (error is CryptographicException or JsonException) { Log.Write(error); return null; }
    }

    static void Write<T>(string path, T? value) where T : class
    {
        if (value == null) File.Delete(path);
        else Store.Write(path, ProtectedData.Protect(JsonSerializer.SerializeToUtf8Bytes(value), null, DataProtectionScope.LocalMachine));
    }
}

public sealed class Certificates : ICertificates
{
    public bool Trusted(string pem) => Use(pem, OpenFlags.ReadOnly, (store, ours) =>
        store.Certificates.Find(X509FindType.FindByThumbprint, ours.Thumbprint, false).Count > 0);

    public void Trust(string pem) => Use(pem, OpenFlags.ReadWrite, (store, ours) => { store.Add(ours); return true; });

    public void Remove(string pem) => Use(pem, OpenFlags.ReadWrite, (store, ours) => { store.Remove(ours); Revocations.Remove(pem); return true; });

    static bool Use(string pem, OpenFlags flags, Func<X509Store, X509Certificate2, bool> action)
    {
        using var ours = X509Certificate2.CreateFromPem(pem);
        using var store = new X509Store(StoreName.Root, StoreLocation.LocalMachine);
        store.Open(flags);
        return action(store, ours);
    }
}

/// <summary>WireGuard's own embeddable service. It sets routes and name servers, and blocks traffic outside the tunnel.</summary>
public sealed partial class WireGuardTunnel : ITunnel
{
    public const string ServiceName = "WireGuardTunnel$Pureline";
    static readonly string File_ = Path.Combine(Store.Folder, "Pureline.conf");

    [LibraryImport("tunnel.dll", EntryPoint = "WireGuardGenerateKeypair")]
    [UnmanagedCallConv(CallConvs = [typeof(System.Runtime.CompilerServices.CallConvCdecl)])]
    private static partial void GenerateKeypair([Out] byte[] publicKey, [Out] byte[] privateKey);

    [LibraryImport("tunnel.dll", EntryPoint = "WireGuardTunnelService", StringMarshalling = StringMarshalling.Utf16)]
    [UnmanagedCallConv(CallConvs = [typeof(System.Runtime.CompilerServices.CallConvCdecl)])]
    [return: MarshalAs(UnmanagedType.I1)]
    private static partial bool RunTunnel(string file);

    /// <summary>The body of the tunnel service process; returns when Windows stops it.</summary>
    public static int Run(string file) => RunTunnel(file) ? 0 : 1;

    public (string Private, string Public) NewKeys()
    {
        var (open, secret) = (new byte[32], new byte[32]);
        GenerateKeypair(open, secret);
        return (Convert.ToBase64String(secret), Convert.ToBase64String(open));
    }

    public void Install(string configuration)
    {
        Remove();
        Store.Write(File_, System.Text.Encoding.UTF8.GetBytes(configuration));
        Commands.Run("sc.exe", "create", ServiceName, "type=", "own", "start=", "auto", "depend=", "Nsi/TcpIp",
            "DisplayName=", "Pureline connection", "binPath=", Command(Environment.ProcessPath!));
        Commands.Run("sc.exe", "sidtype", ServiceName, "unrestricted");  // WireGuard's firewall rules depend on it
        Commands.Run("sc.exe", "failure", ServiceName, "reset=", "60", "actions=", "restart/2000/restart/5000/restart/30000");
    }

    public static string Command(string program) => $"\"{program}\" /service \"{File_}\"";

    public void Start() => With(service =>
    {
        // Also after a restart of the PC, until the person turns it off.
        Commands.Run("sc.exe", "config", ServiceName, "start=", "auto");
        if (service.Status == ServiceControllerStatus.Stopped) { Outside.Remember(); service.Start(); }
        return true;
    });

    public void Stop() => With(service =>
    {
        Commands.Run("sc.exe", "config", ServiceName, "start=", "demand");
        if (service.Status != ServiceControllerStatus.Stopped)
        {
            if (service.CanStop) service.Stop();
            service.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(30));
        }
        return true;
    });

    public void Remove()
    {
        if (Installed)
        {
            Stop();
            Commands.Run("sc.exe", "delete", ServiceName);
            for (var i = 0; Installed && i < 50; i++) Thread.Sleep(100);  // Windows finishes the removal on its own time
        }
        File.Delete(File_);
    }

    public static bool Installed => Array.Exists(ServiceController.GetServices(), s => s.ServiceName == ServiceName);

    public TunnelState State => With(service => service.Status switch
    {
        ServiceControllerStatus.Running => TunnelState.Running,
        ServiceControllerStatus.Stopped => Commands.ExitCode(ServiceName) == 0 ? TunnelState.Stopped : TunnelState.Failed,
        ServiceControllerStatus.StopPending => TunnelState.Stopped,
        _ => TunnelState.Starting,
    });

    static T? With<T>(Func<ServiceController, T> action)
    {
        if (!Installed) return default;
        using var service = new ServiceController(ServiceName);
        return action(service);
    }
}

public static partial class Commands
{
    public static void Run(string program, params string[] arguments)
    {
        // The full path: a program of the same name in another folder must never run with these rights.
        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, program)) { CreateNoWindow = true, UseShellExecute = false };
        foreach (var argument in arguments) start.ArgumentList.Add(argument);
        using var process = Process.Start(start)!;
        process.WaitForExit();
        if (process.ExitCode != 0) throw new InvalidOperationException($"{program} {arguments[0]} {process.ExitCode}");
    }

    [StructLayout(LayoutKind.Sequential)]
    struct ServiceStatus { public uint Type, State, Accepted, ExitCode, SpecificExitCode, CheckPoint, WaitHint; }

    [LibraryImport("advapi32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool QueryServiceStatus(nint service, out ServiceStatus status);

    public static uint ExitCode(string service)
    {
        using var controller = new ServiceController(service);
        // 1077: not started since Windows started, which is not a failure.
        return QueryServiceStatus(controller.ServiceHandle.DangerousGetHandle(), out var status) && status.ExitCode != 1077 ? status.ExitCode : 0;
    }
}
