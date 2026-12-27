namespace Pureline;

public enum Phase { Off, Connecting, Checking, On, Unconfirmed, Failed }

/// <summary>What the window needs to know. It crosses the pipe, so it holds no keys or tokens.</summary>
public sealed record State(bool Joined, Phase Phase, bool Trusted, bool Removed, string Person, string Level, bool Busy, string? Error,
    bool Locked = false, string Version = "", bool OffersApps = false);

/// <summary>The answer about the apps that cannot be filtered. List is null when it could not be read; Problem is an entry in Texts.</summary>
public sealed record AppsAnswer(AppList? List, string? Problem = null);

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

public interface IVault { Membership? Load(); void Save(Membership? value); CodeLock? LoadLock(); void SaveLock(CodeLock? value); }

/// <summary>This PC's membership and connection. Lives in the background service; one operation at a time.</summary>
public sealed class Device(ITunnel tunnel, ICertificates certificates, IVault vault, Func<JoinClient> service, Func<Task<bool>> health,
    Func<Report?>? outside = null, Action<bool>? serviceLock = null)
{
    readonly SemaphoreSlim gate = new(1, 1);
    Membership? member = LoadMembership(vault);
    CodeLock? held = LoadLock(vault);
    bool removed, busy, answered;
    bool offersApps;  // the server has the list of apps that cannot be filtered; an older one does not
    int silent;
    string? error;
    DateTime levelRead = DateTime.MinValue, appsAsked = DateTime.MinValue;

    static Membership? LoadMembership(IVault vault)
    {
        if (vault.Load() is { } current) return current;
        if (vault.LoadLock()?.Backup is not { } backup) return null;
        vault.Save(backup);
        return backup;
    }

    static CodeLock? LoadLock(IVault vault)
    {
        var saved = vault.LoadLock();
        var resumed = saved?.Resume(DateTime.UtcNow, Environment.TickCount64);
        if (resumed != saved) vault.SaveLock(resumed);
        return resumed;
    }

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
            return new(current != null || Locked, current == null && Locked ? Phase.Failed : phase, current != null && certificates.Trusted(current.Certificate), removed,
                current?.Person ?? "", current?.Level ?? "", busy, error, Locked, Update.Current.ToString(3), offersApps);
        }
    }

    // Removal from the account opens the lock, so a forgotten code can always be solved by whoever manages the account.
    internal bool Locked => held != null;
    void NeedsUnlocked() { if (Locked) throw new PurelineException("lock.held"); }

    public Task SetLock(string code) => Work(() =>
    {
        NeedsUnlocked();
        // Locking a PC that does not filter yet would keep it that way.
        if (removed || member == null || tunnel.State != TunnelState.Running || !certificates.Trusted(member.Certificate)) throw new PurelineException("lock.notReady");
        var made = CodeLock.Create(code) with { Backup = member };
        vault.SaveLock(made);
        held = made;
        try { serviceLock?.Invoke(true); }
        catch { OpenLock(); throw; }
        return Task.CompletedTask;
    });

    void OpenLock()
    {
        if (!Locked) return;
        vault.SaveLock(null);
        held = null;
        serviceLock?.Invoke(false);
        if (member == null) { tunnel.Remove(); vault.Save(null); }
    }

    public Task Unlock(string code) => Work(() =>
    {
        if (held is not { } current) return Task.CompletedTask;
        if (current.Waiting(Environment.TickCount64)) throw new PurelineException("lock.wait");
        if (current.Opens(code)) { OpenLock(); return Task.CompletedTask; }
        var next = current.AfterWrong(DateTime.UtcNow);
        vault.SaveLock(next);
        held = next;
        throw new PurelineException("lock.wrong");
    });

    public Task Join(string code, string name) => Work(async () =>
    {
        NeedsUnlocked();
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
            (removed, levelRead, appsAsked) = (false, DateTime.UtcNow, DateTime.MinValue);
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

    public Task TurnOff() => Work(() => { NeedsUnlocked(); tunnel.Stop(); return Task.CompletedTask; });

    /// <summary>
    /// Outside the tunnel: the server closes it while removing the device, so an answer through it never arrives.
    /// If the server cannot be told, filtering comes back, because a device it still knows could not join again cleanly.
    /// </summary>
    public Task Leave() => Work(async () =>
    {
        NeedsUnlocked();
        if (member == null) { tunnel.Remove(); vault.Save(null); return; }
        var connected = tunnel.State is TunnelState.Running or TunnelState.Starting;
        if (connected) tunnel.Stop();
        try { await LeaveOutside(member.Token); }
        catch (PurelineException refused) when (refused.Key == "join.removed") { }
        catch (PurelineException) when (connected) { Connect(); throw; }
        tunnel.Remove();
        certificates.Remove(member.Certificate);
        vault.Save(null);
        vault.SaveLock(null);
        (member, held, removed, offersApps) = (null, null, false, false);
    });

    public async Task<AppsAnswer> Apps()
    {
        if (member is not { } current) return new(null, "apps.failed");
        try
        {
            var list = await service().Apps(current.Token);
            if (member?.Token == current.Token) offersApps = true;
            return new(list);
        }
        catch (PurelineException) { return new(null, "apps.failed"); }
    }

    public async Task<AppsAnswer> Choose(string app, string choice)
    {
        // Checked here too, not only in the window: anybody signed in to this PC can speak to the service.
        if (Locked) return (await Apps()) with { Problem = "lock.held" };
        if (member is { } current)
            try { await service().Choose(current.Token, app, choice); }
            catch (PurelineException) { }
        // Always read again: saving closes this PC's connections, so the answer to it can get lost.
        var now = await Apps();
        return now.List?.Apps.Any(a => a.Id == app && a.Choice == choice) == true ? now : now with { Problem = "apps.notSaved" };
    }

    /// <summary>Called every few seconds: the filter's own answer, and now and then the level.</summary>
    public async Task Refresh()
    {
        var report = outside?.Invoke();
        if (!removed && member is { } known && report is { Removed: true } && report.Fresh(known.Token))
            await Removed(known);
        if (Locked)
            try { await KeepOn(); }
            catch (Exception error) { Log.Write(error); }  // The account can still release a PC whose tunnel cannot start.
        if (tunnel.State == TunnelState.Running)
        {
            var ready = await health();
            (answered, silent) = (ready, ready ? 0 : silent + 1);
        }
        else (answered, silent) = (false, 0);

        var current = member;
        if (current == null || busy || removed) return;
        if (tunnel.State == TunnelState.Running && report is { Removed: false } && report.Fresh(current.Token))
        {
            Learn(current, report.Person, report.Level);
        }
        else if (DateTime.UtcNow - levelRead >= TimeSpan.FromSeconds(30))
        {
            levelRead = DateTime.UtcNow;
            try
            {
                var (person, level) = await service().Read(current.Token);
                Learn(current, person, level);
            }
            catch (PurelineException refused) { if (refused.Key == "join.removed") await Removed(current); }  // offline: keep the last known level
        }
        // Asked apart from the level, because a level reported from outside the tunnel says nothing about the list.
        if (offersApps || removed || member is not { Level: "high" } || DateTime.UtcNow - appsAsked < TimeSpan.FromSeconds(30)) return;
        appsAsked = DateTime.UtcNow;
        await Apps();
    }

    async Task Removed(Membership current)
    {
        await gate.WaitAsync();
        try
        {
            if (member?.Token != current.Token) return;
            OpenLock();
            removed = true;
        }
        finally { gate.Release(); }
    }

    void Learn(Membership current, string person, string level)
    {
        if ((person, level) == (current.Person, current.Level) || !ReferenceEquals(member, current)) return;
        var next = current with { Person = person, Level = level };
        vault.Save(next);
        member = next;
    }

    /// <summary>A locked PC filters again if somebody stopped the connection or took the approval away by other means.</summary>
    async Task KeepOn()
    {
        if (!await gate.WaitAsync(0)) return;  // an operation is running; the next round looks again
        try
        {
            if (member == null || !Locked) return;
            if (!certificates.Trusted(member.Certificate)) certificates.Trust(member.Certificate);
            if (tunnel.State == TunnelState.Stopped) Connect();
        }
        finally { gate.Release(); }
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
        var (routes, dns) = (string.Join(", ", [.. joined.AllowedIps, $"{joined.Dns}/32", "192.0.2.2/32"]), $"DNS = {joined.Dns}\n");
        // The filter's own two addresses by name too: many home routers use 10.0.0.x, and that nearer route would win over the tunnel's.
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
