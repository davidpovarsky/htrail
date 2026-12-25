namespace Pureline;

public enum Phase { Off, Connecting, Checking, On, Unconfirmed, Failed }

/// <summary>What the window needs to know. It crosses the pipe, so it holds no keys or tokens.</summary>
public sealed record State(bool Joined, Phase Phase, bool Trusted, bool Removed, string Person, string Level, bool Busy, string? Error);

public enum TunnelState { Stopped, Starting, Running, Failed }

public interface ITunnel
{
    (string Private, string Public) NewKeys();
    void Install(string configuration);  // replaces an earlier one; does not start it
    void Start();
    void Stop();
    void Remove();
    TunnelState State { get; }
}

public interface ICertificates { bool Trusted(string pem); void Trust(string pem); void Remove(string pem); }

public interface IVault { Membership? Load(); void Save(Membership? value); }

/// <summary>This PC's membership and connection. Lives in the background service; one operation at a time.</summary>
public sealed class Device(ITunnel tunnel, ICertificates certificates, IVault vault, Func<JoinClient> service, Func<Task<bool>> health)
{
    readonly SemaphoreSlim gate = new(1, 1);
    Membership? member = vault.Load();
    bool removed, busy, answered;
    int silent;
    string? error;
    DateTime levelRead = DateTime.MinValue;

    public State State
    {
        get
        {
            var current = member;
            var phase = tunnel.State switch
            {
                TunnelState.Starting => Phase.Connecting,
                TunnelState.Failed => Phase.Failed,
                TunnelState.Running => answered ? Phase.On : silent < 3 ? Phase.Checking : Phase.Unconfirmed,
                _ => Phase.Off,
            };
            return new(current != null, phase, current != null && certificates.Trusted(current.Certificate), removed,
                current?.Person ?? "", current?.Level ?? "", busy, error);
        }
    }

    public Task Join(string code, string name) => Work(async () =>
    {
        if (member != null) return;
        var join = service();
        var keys = tunnel.NewKeys();
        var joined = await join.Join(code, keys.Public, name);
        try
        {
            tunnel.Install(Configuration(joined, keys.Private));
            var (person, level) = await join.Read(joined.Token);
            var value = new Membership(joined.Token, joined.Certificate, person, level);
            vault.Save(value);
            member = value;
            (removed, levelRead) = (false, DateTime.UtcNow);
        }
        catch
        {
            // The code is spent, so a half-joined device must not stay on the server.
            try { await join.Leave(joined.Token); } catch (PurelineException) { }
            tunnel.Remove();
            throw;
        }
        Connect();
    });

    public Task Trust() => Work(() =>
    {
        if (member != null) certificates.Trust(member.Certificate);
        return Task.CompletedTask;
    });

    public Task TurnOn() => Work(() => { if (member != null) Connect(); return Task.CompletedTask; });

    public Task TurnOff() => Work(() => { tunnel.Stop(); return Task.CompletedTask; });

    /// <summary>
    /// Outside the tunnel: the server closes it while removing the device, so an answer through it never arrives.
    /// If the server cannot be told, filtering comes back, because a device it still knows could not join again cleanly.
    /// </summary>
    public Task Leave() => Work(async () =>
    {
        if (member == null) return;
        var connected = tunnel.State is TunnelState.Running or TunnelState.Starting;
        if (connected) tunnel.Stop();
        try { await LeaveOutside(member.Token); }
        catch (PurelineException refused) when (refused.Key == "join.removed") { }
        catch (PurelineException) when (connected) { Connect(); throw; }
        tunnel.Remove();
        certificates.Remove(member.Certificate);
        vault.Save(null);
        (member, removed) = (null, false);
    });

    /// <summary>Called every few seconds: the filter's own answer, and now and then the level.</summary>
    public async Task Refresh()
    {
        if (tunnel.State == TunnelState.Running)
        {
            var ready = await health();
            (answered, silent) = (ready, ready ? 0 : silent + 1);
        }
        else (answered, silent) = (false, 0);

        var current = member;
        if (current == null || busy || DateTime.UtcNow - levelRead < TimeSpan.FromSeconds(30)) return;
        levelRead = DateTime.UtcNow;
        try
        {
            var (person, level) = await service().Read(current.Token);
            removed = false;
            if ((person, level) == (current.Person, current.Level) || !ReferenceEquals(member, current)) return;
            var next = current with { Person = person, Level = level };
            vault.Save(next);
            member = next;
        }
        catch (PurelineException refused) { removed |= refused.Key == "join.removed"; }  // offline: keep the last known level
    }

    async Task LeaveOutside(string token)
    {
        for (var attempt = 0; ; attempt++)
        {
            try { await service().Leave(token); return; }
            // The ordinary network may need a moment after the tunnel.
            catch (PurelineException refused) when (refused.Key == "join.unreachable" && attempt < 2) { await Task.Delay(1000); }
        }
    }

    void Connect()
    {
        (answered, silent) = (false, 0);
        tunnel.Start();
    }

    async Task Work(Func<Task> operation)
    {
        await gate.WaitAsync();
        (busy, error) = (true, null);
        try { await operation(); }
        catch (PurelineException problem) { error = problem.Key; }
        catch (Exception problem)
        {
            Log.Write(problem);
            error = "error.system";
        }
        finally { busy = false; gate.Release(); }
    }

    internal static string Configuration(Joined joined, string privateKey)
    {
        // The file is line based, so a line break in an answer could add settings of its own.
        string[] values = [joined.Address, joined.Dns, joined.Endpoint, joined.ServerPublicKey, .. joined.AllowedIps];
        if (values.Any(v => v.Any(c => char.IsControl(c) || c == '#')))
            throw new PurelineException("join.rejected");
#if LIMITED_ROUTES
        var (routes, dns) = ("185.15.58.0/23, 208.80.152.0/22, 198.35.26.0/23, 192.0.2.2/32, 10.0.0.53/32", "");
#else
        var (routes, dns) = (string.Join(", ", joined.AllowedIps), $"DNS = {joined.Dns}\n");
        // Without the default route WireGuard would not block traffic outside the tunnel.
        if (!joined.AllowedIps.Contains("0.0.0.0/0")) throw new PurelineException("join.rejected");
#endif
        return $"""
            [Interface]
            PrivateKey = {privateKey}
            Address = {joined.Address}/32
            MTU = 1280
            {dns}
            [Peer]
            PublicKey = {joined.ServerPublicKey}
            AllowedIPs = {routes}
            Endpoint = {joined.Endpoint}
            PersistentKeepalive = 25

            """;
    }
}

public static class Log
{
    /// <summary>Only the kind and place of a failure: messages can hold addresses.</summary>
    public static void Write(Exception error)
    {
        try { System.Diagnostics.EventLog.WriteEntry("Application", $"Pureline: {error.GetType().Name} {error.HResult:x8}\n{error.StackTrace}", System.Diagnostics.EventLogEntryType.Warning); }
        catch (Exception) { }  // logging must never stop the filter
    }
}
