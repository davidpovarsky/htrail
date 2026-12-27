using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using Pureline;
using Xunit;

namespace Tests;

sealed class FakeTunnel : ITunnel
{
    public string? Configuration;
    public bool Refuses, CannotStart;
    public TunnelState State { get; set; }
    public (string, string) NewKeys() => (Convert.ToBase64String(new byte[32]), Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)));
    public void Install(string configuration) { if (Refuses) throw new InvalidOperationException(); Configuration = configuration; }
    public void Start() { if (CannotStart) throw new InvalidOperationException(); State = TunnelState.Running; }
    public void Stop() => State = TunnelState.Stopped;
    public void Remove() => (Configuration, State) = (null, TunnelState.Stopped);
}

sealed class FakeCertificates : ICertificates
{
    public readonly HashSet<string> Known = [];
    public bool Trusted(string pem) => Known.Contains(pem);
    public void Trust(string pem) => Known.Add(pem);
    public void Remove(string pem) => Known.Remove(pem);
}

sealed class FakeVault : IVault { public Membership? Value; public CodeLock? Code; public Membership? Load() => Value; public void Save(Membership? value) => Value = value;
    public CodeLock? LoadLock() => Code; public void SaveLock(CodeLock? value) => Code = value; }

/// <summary>The real join service (server/pureline-devices) on this computer, with a stand-in for its tunnel.</summary>
public sealed class JoinServer : IDisposable
{
    readonly Process process;
    readonly string folder = Directory.CreateTempSubdirectory("pureline").FullName;
    public string Url = "";
    public string[] Codes = [];

    public JoinServer()
    {
        var root = new DirectoryInfo(AppContext.BaseDirectory);
        while (!File.Exists(Path.Combine(root!.FullName, "macapp", "Tests", "join_service.py"))) root = root.Parent;
        using var key = RSA.Create(2048);
        using var certificate = new CertificateRequest("CN=Pureline test", key, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1)
            .CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1), DateTimeOffset.UtcNow.AddDays(1));
        var (pem, ready) = (Path.Combine(folder, "ca.pem"), Path.Combine(folder, "ready.json"));
        File.WriteAllText(pem, certificate.ExportCertificatePem());
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("PURELINE_PYTHON") ?? "python") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true };
        foreach (var a in new[] { "-B", Path.Combine(root.FullName, "macapp", "Tests", "join_service.py"), pem, ready }) start.ArgumentList.Add(a);
        process = Process.Start(start)!;
        for (var i = 0; !File.Exists(ready) && i < 200 && !process.HasExited; i++) Thread.Sleep(50);
        if (process.HasExited) throw new InvalidOperationException(process.StandardError.ReadToEnd());
        Thread.Sleep(100);
        using var json = JsonDocument.Parse(File.ReadAllText(ready));
        Url = json.RootElement.GetProperty("url").GetString()!;
        Codes = [.. json.RootElement.GetProperty("codes").EnumerateArray().Select(c => c.GetString()!)];
    }

    public async Task<string> Count() { using var http = new HttpClient(); return await http.GetStringAsync(Url + "/count"); }
    public void Dispose() { process.Kill(); process.WaitForExit(); Directory.Delete(folder, true); }
}

public class DeviceTests
{
    readonly FakeTunnel tunnel = new();
    readonly FakeCertificates certificates = new();
    readonly FakeVault vault = new();
    bool ready = true;

    Device New(string? url) => new(tunnel, certificates, vault, () => new JoinClient(url), () => Task.FromResult(ready));

    [Fact]
    public async Task Joins_filters_and_leaves_with_the_real_service()
    {
        using var server = new JoinServer();
        var device = New(server.Url);
        await device.Join($" {server.Codes[0][..5].ToLowerInvariant()}-{server.Codes[0][5..]} ", "PC");
        var state = device.State;
        Assert.Null(state.Error);
        Assert.Equal(("דנה", "high", Phase.Checking), (state.Person, state.Level, state.Phase));
        Assert.Contains("AllowedIPs = 0.0.0.0/0, ::/0, 10.0.0.53/32, 192.0.2.2/32", tunnel.Configuration);
        Assert.Contains("DNS = 10.0.0.53", tunnel.Configuration);

        await device.Refresh();
        Assert.Equal("status.approval", Sentence.For(device.State).Key);  // never "on" before the approval
        await device.Trust();
        Assert.Equal("status.on", Sentence.For(device.State).Key);

        Assert.Equal("1", await server.Count());
        var again = New(server.Url);  // the service restarted
        Assert.True(again.State.Joined);
        await again.Leave();
        Assert.Equal("0", await server.Count());
        Assert.Equal((false, null, 0), (again.State.Joined, tunnel.Configuration, certificates.Known.Count));
        Assert.Null(vault.Value);
    }

    [Fact]
    public async Task A_failed_join_leaves_nothing_behind()
    {
        using var server = new JoinServer();
        tunnel.Refuses = true;
        var device = New(server.Url);
        await device.Join(server.Codes[0], "PC");
        Assert.Equal("error.system", device.State.Error);
        Assert.Equal("0", await server.Count());

        await device.Join("AAAAAAAAAA", "PC");
        Assert.Equal("join.badCode", device.State.Error);
        Assert.False(device.State.Joined);
    }

    [Fact]
    public async Task Removal_from_the_account_is_shown_and_can_be_finished_here()
    {
        using var server = new JoinServer();
        await New(server.Url).Join(server.Codes[0], "PC");
        await new JoinClient(server.Url).Leave(vault.Value!.Token);
        var device = New(server.Url);
        await device.Refresh();
        Assert.Equal("status.removed", Sentence.For(device.State).Key);
        await device.Leave();
        Assert.False(device.State.Joined);
    }

    [Fact]
    public async Task A_silent_filter_is_never_shown_as_on()
    {
        vault.Value = new("t", "pem", "דנה", "high");
        certificates.Trust("pem");
        var device = New("https://192.0.2.1");
        await device.TurnOn();
        ready = false;
        // A level read would wait for the network here, so only the filter is asked.
        foreach (var _ in new int[3]) await Task.WhenAny(device.Refresh(), Task.Delay(200));
        Assert.Equal("status.unconfirmed", Sentence.For(device.State).Key);
        await device.TurnOff();
        Assert.Equal("status.off", Sentence.For(device.State).Key);
    }

    [Fact]
    public async Task Leaving_speaks_to_the_server_outside_the_tunnel_and_filtering_returns_if_it_fails()
    {
        vault.Value = new("t", "pem", "דנה", "high");
        var during = new List<TunnelState>();
        var device = new Device(tunnel, certificates, vault, () => { during.Add(tunnel.State); return new JoinClient("http://127.0.0.1:1"); }, () => Task.FromResult(true));
        await device.TurnOn();
        await device.Leave();
        Assert.All(during, state => Assert.Equal(TunnelState.Stopped, state));
        Assert.Equal("join.unreachable", device.State.Error);
        Assert.Equal((true, TunnelState.Running), (device.State.Joined, tunnel.State));
    }

    [Fact]
    public async Task A_locked_PC_stays_on_until_the_code_or_the_account_opens_it()
    {
        vault.Value = new("t", "pem", "דנה", "high");
        Report? report = null;
        Device Fresh() => new(tunnel, certificates, vault, () => throw new PurelineException("join.unreachable"), () => Task.FromResult(true), () => report);
        var device = Fresh();
        await device.TurnOn();
        await device.SetLock("2468");
        Assert.Equal("lock.notReady", device.State.Error);  // not approved yet
        await device.Trust();
        await device.SetLock("246");
        Assert.Equal("lock.short", device.State.Error);
        await device.SetLock("2468");
        Assert.True(device.State.Locked);
        await device.TurnOff();
        Assert.Equal(("lock.held", TunnelState.Running), (device.State.Error, tunnel.State));
        await device.Leave();
        Assert.Equal(("lock.held", true), (device.State.Error, device.State.Joined));

        tunnel.State = TunnelState.Stopped;  // stopped and disapproved behind its back
        certificates.Known.Clear();
        await device.Refresh();
        Assert.Equal((TunnelState.Running, 1), (tunnel.State, certificates.Known.Count));

        for (var i = 0; i < 5; i++) await device.Unlock("0000");
        Assert.Equal("lock.wrong", device.State.Error);
        device = Fresh();  // a restart does not give new guesses
        await device.Unlock("2468");
        Assert.Equal(("lock.wait", true), (device.State.Error, device.State.Locked));
        vault.Code = vault.Code! with { Until = default };
        device = Fresh();
        await device.Unlock("2468");
        Assert.Null(device.State.Error);
        Assert.False(device.State.Locked);

        await device.SetLock("1357");
        report = new(Report.Mark("somebody else"), DateTime.UtcNow, true, "", "");
        await device.Refresh();
        Assert.True(device.State.Locked);
        report = new(Report.Mark("t"), DateTime.UtcNow, true, "", "");
        await device.Refresh();
        Assert.Equal((true, false), (device.State.Removed, device.State.Locked));
        Assert.Null(vault.Code);
        Assert.False(Fresh().State.Locked);
        await device.SetLock("1357");
        Assert.Equal("lock.notReady", device.State.Error);
    }

    [Fact]
    public async Task Removal_while_off_opens_the_saved_lock_on_the_first_account_read()
    {
        using var server = new JoinServer();
        var device = New(server.Url);
        await device.Join(server.Codes[0], "PC");
        await device.Trust();
        await device.SetLock("2468");
        Assert.True(device.State.Locked);
        using var account = new JoinClient(server.Url);
        await account.Leave(vault.Value!.Token);
        var changes = new List<bool>();
        var restarted = new Device(tunnel, certificates, vault, () => new JoinClient(server.Url), () => Task.FromResult(false),
            serviceLock: changes.Add);
        await restarted.Refresh();
        Assert.Equal([false], changes);
        Assert.True(restarted.State.Removed);
        Assert.False(New(server.Url).State.Locked);
    }

    [Fact]
    public async Task Removal_is_checked_even_when_starting_the_stopped_tunnel_throws()
    {
        using var server = new JoinServer();
        var device = New(server.Url);
        await device.Join(server.Codes[0], "PC");
        await device.Trust();
        await device.SetLock("2468");
        using var account = new JoinClient(server.Url);
        await account.Leave(vault.Value!.Token);
        tunnel.Stop();
        tunnel.CannotStart = true;
        device = New(server.Url);
        Assert.True(device.State.Locked);
        await device.Refresh();
        Assert.True(device.State.Removed);
        Assert.Null(vault.Code);
    }

    [Fact]
    public async Task A_lock_without_membership_still_offers_unlock_and_cleans_the_orphan()
    {
        vault.Code = CodeLock.Create("2468");  // saved before locks had a backup
        tunnel.Configuration = "old";
        tunnel.Start();
        var device = New(null);
        Assert.True(device.State.Joined && device.State.Locked);
        await device.Join("another", "PC");
        Assert.Equal("lock.held", device.State.Error);
        await device.Leave();
        Assert.Equal("lock.held", device.State.Error);
        await device.Unlock("2468");
        Assert.False(device.State.Joined);
        Assert.Null(vault.Code);
        Assert.Null(tunnel.Configuration);
    }

    [Fact]
    public async Task A_new_lock_recovers_the_membership_needed_for_removal_and_certificate_cleanup()
    {
        using var server = new JoinServer();
        var device = New(server.Url);
        await device.Join(server.Codes[0], "PC");
        await device.Trust();
        await device.SetLock("2468");
        using var account = new JoinClient(server.Url);
        await account.Leave(vault.Value!.Token);
        vault.Value = null;
        device = New(server.Url);
        await device.Refresh();
        Assert.True(device.State.Removed && !device.State.Locked);
        await device.Leave();
        Assert.Empty(certificates.Known);
        Assert.Null(tunnel.Configuration);
    }

    [Fact]
    public void Changing_the_clock_cannot_shorten_or_extend_the_wait_across_restarts()
    {
        var now = DateTime.UtcNow;
        var ahead = now.AddMonths(1);
        var code = CodeLock.Create("2468");
        for (var i = 0; i < 5; i++) code = code.AfterWrong(ahead, 100_000);
        code = code.Resume(now, 110_000).Resume(ahead.AddMonths(1), 120_000);
        Assert.True(code.Waiting(159_999));
        Assert.False(code.Waiting(160_000));
        Assert.Equal(5, code.Wrong);
        var legacy = (code with { UntilTick = null }).Resume(now, 100);
        Assert.True(legacy.Waiting(101));
        Assert.False(legacy.Waiting(60_100));
        var reboot = (code with { Wrong = 15, UntilTick = long.MaxValue }).Resume(now, 1_000);
        Assert.True(reboot.Waiting(3_600_999));
        Assert.False(reboot.Waiting(3_601_000));
    }

    [Fact]
    public async Task Permissions_follow_the_code_and_roll_back_a_failed_lock()
    {
        var changes = new List<bool>();
        var fail = true;
        vault.Value = new("t", "pem", "person", "high");
        var device = new Device(tunnel, certificates, vault, () => throw new PurelineException("join.unreachable"),
            () => Task.FromResult(false), () => new(Report.Mark("t"), DateTime.UtcNow.AddMinutes(-5), true, "", ""),
            locked => { changes.Add(locked); if (locked && fail) throw new IOException(); });
        await device.TurnOn();
        await device.Trust();
        await device.SetLock("2468");
        Assert.Null(vault.Code);
        Assert.Equal([true, false], changes);
        fail = false;
        await device.SetLock("2468");
        await device.Unlock("1111");
        await device.Refresh();
        Assert.True(device.State.Locked);
        Assert.Equal([true, false, true], changes);
        await device.Unlock("2468");
        Assert.Equal([true, false, true, false], changes);
        Assert.Null(vault.Code);
    }

    [Fact]
    public async Task Apps_that_cannot_be_filtered_are_chosen_here_but_not_while_locked()
    {
        using var server = new JoinServer();
        var device = New(server.Url);
        Assert.Equal("apps.failed", (await device.Apps()).Problem);
        await device.Join(server.Codes[0], "PC");
        Assert.False(device.State.OffersApps);  // the window shows the row only after the server really gave the list
        await device.Refresh();
        Assert.True(device.State.OffersApps);
        var list = (await device.Apps()).List!;
        Assert.Equal("block", list.Undecided);  // a new PC starts with them blocked
        Assert.True(list.Apps.Length > 50 && list.Apps.All(a => a.Choice == null && !a.Managed && a.Names["he"] != ""));
        foreach (var choice in new[] { "block", "open" })
        {
            var answer = await device.Choose("whatsapp", choice);
            Assert.Null(answer.Problem);
            Assert.Equal("whatsapp", Assert.Single(answer.List!.Apps, a => a.Choice == choice).Id);
        }
        Assert.Equal("apps.notSaved", (await device.Choose("no-such-app", "open")).Problem);

        await device.Trust();
        await device.SetLock("2468");
        var refused = await device.Choose("telegram", "open");
        Assert.Equal("lock.held", refused.Problem);
        Assert.Null(refused.List!.Apps.Single(a => a.Id == "telegram").Choice);
    }

    [Fact]
    public async Task A_blocked_PC_learns_from_outside_the_tunnel_that_it_was_opened()
    {
        vault.Value = new("t", "pem", "דנה", "blocked");
        var device = new Device(tunnel, certificates, vault, () => throw new PurelineException("join.unreachable"), () => Task.FromResult(false),
            () => new(Report.Mark("t"), DateTime.UtcNow, false, "דנה", "high"));
        await device.TurnOn();
        await device.Refresh();
        Assert.Equal(("high", "high"), (device.State.Level, vault.Value.Level));
    }

    [Theory]
    [InlineData("http://example.com"), InlineData(""), InlineData(null), InlineData("ftp://x")]
    public void Joining_needs_https(string? address) => Assert.Equal("join.notOpen", Assert.Throws<PurelineException>(() => new JoinClient(address)).Key);

    [Fact]
    public void An_answer_cannot_add_settings_or_drop_the_default_route()
    {
        var good = new Joined("10.64.0.2", "t", "10.0.0.53", "192.0.2.1:51822", "k=", "pem", ["0.0.0.0/0", "::/0"]);
        Assert.Contains("PublicKey = k=", Device.Configuration(good, "p"));
        Assert.Throws<PurelineException>(() => Device.Configuration(good with { Endpoint = "x\nPreUp = calc" }, "p"));
        Assert.Throws<PurelineException>(() => Device.Configuration(good with { AllowedIps = ["10.0.0.0/8"] }, "p"));
    }
}

public class UpdateTests
{
    [Fact]
    public void Repair_requires_a_failed_start_and_a_service_that_is_still_down()
    {
        foreach (var status in new[] { ServiceControllerStatus.Running, ServiceControllerStatus.StartPending, ServiceControllerStatus.StopPending })
            Assert.False(Setup.CannotStart(() => status, () => throw new Exception("must not start")));
        var state = ServiceControllerStatus.Stopped;
        Assert.False(Setup.CannotStart(() => state, () => { }));
        Assert.True(Setup.CannotStart(() => state, () => throw new InvalidOperationException()));
        Assert.False(Setup.CannotStart(() => state, () => { state = ServiceControllerStatus.StartPending; throw new System.ServiceProcess.TimeoutException(); }));
    }

    sealed class TestPermissions() : ObjectSecurity<int>(false, ResourceType.Service);

    [Fact]
    public void Restoring_preserves_custom_rights_and_damaged_backups_restore_service_defaults()
    {
        var permissions = new TestPermissions();
        permissions.SetSecurityDescriptorSddlForm(ServicePermissions.DefaultAccess + "(A;;0x4;;;LS)");
        var original = permissions.GetSecurityDescriptorBinaryForm();
        ServicePermissions.Restrict(permissions);
        ServicePermissions.Restore(permissions, () => original);
        Assert.Equal(original, permissions.GetSecurityDescriptorBinaryForm());
        var defaults = new TestPermissions();
        defaults.SetSecurityDescriptorSddlForm(ServicePermissions.DefaultAccess);
        foreach (byte[] damaged in new byte[][] { [], [0, 1, 2], new byte[32], original[..^3] })
        {
            ServicePermissions.Restrict(permissions);
            ServicePermissions.Restore(permissions, () => damaged);
            Assert.Equal(defaults.GetSecurityDescriptorBinaryForm(), permissions.GetSecurityDescriptorBinaryForm());
        }
    }

    [Fact]
    public void Cleanup_preserves_every_registered_program_after_an_interrupted_update()
    {
        const string folder = @"C:\Program Files\Pureline\1.0.1";
        const string old = folder + @"\Pureline.exe";
        Assert.True(Setup.Referenced(folder, null, old));
        Assert.True(Setup.Referenced(folder, $"\"{old}\" --uninstall"));
        Assert.True(Setup.Referenced(folder, $"\"{old.ToUpperInvariant()}\" --quiet"));
        Assert.False(Setup.Referenced(folder, folder + @"0\Pureline.exe", null));
    }

    [Fact]
    public void An_installer_that_never_started_can_be_retried()
    {
        var folder = Directory.CreateTempSubdirectory();
        var tried = Path.Combine(folder.FullName, "tried");
        try
        {
            Assert.Throws<IOException>(() => Update.Launch(tried, "1.0.1", () => throw new IOException()));
            Assert.False(File.Exists(tried));
            Update.Launch(tried, "1.0.1", () => Assert.False(File.Exists(tried)));
            Assert.Equal("1.0.1", File.ReadAllText(tried));
        }
        finally { folder.Delete(true); }
    }

    [Fact]
    public void Administrators_keep_query_start_and_repair_rights_and_System_can_still_update()
    {
        var permissions = new TestPermissions();
        permissions.SetSecurityDescriptorSddlForm("D:(A;;0x201fd;;;SY)(A;;0xf01ff;;;BA)(A;;0x2018d;;;IU)");
        ServicePermissions.Restrict(permissions);
        ServicePermissions.Restrict(permissions);
        int Rights(WellKnownSidType who) => permissions.GetAccessRules(true, false, typeof(SecurityIdentifier))
            .Cast<AccessRule<int>>().Where(rule => ((SecurityIdentifier)rule.IdentityReference).IsWellKnown(who))
            .Aggregate(0, (mask, rule) => mask | rule.Rights);
        Assert.Equal(0xf01ff & ~0x10022, Rights(WellKnownSidType.BuiltinAdministratorsSid));
        Assert.Equal(0x10022, Rights(WellKnownSidType.LocalSystemSid) & 0x10022);
        Assert.Equal(0x2018d, Rights(WellKnownSidType.InteractiveSid));
    }

    [Fact]
    public async Task The_package_must_match_the_signed_hash_and_is_read_from_the_verified_stream()
    {
        byte[] bytes = [1, 2, 3];
        var release = new Release("1.0.1", "", Convert.ToHexString(SHA256.HashData(bytes)));
        using var package = new MemoryStream(bytes);
        await Update.Verify(package, release, default);
        Assert.Equal(0, package.Position);
        bytes[1]++;
        await Assert.ThrowsAsync<InvalidDataException>(() => Update.Verify(package, release, default));
    }

    [Fact]
    public void Only_a_newer_release_with_our_signature_is_taken()
    {
        using var ours = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        using var other = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var key = ours.ExportSubjectPublicKeyInfo();
        byte[] Feed(ECDsa by, string version)
        {
            var release = JsonSerializer.SerializeToUtf8Bytes(new Release(version, "https://example.com/a.zip", "00"));
            return JsonSerializer.SerializeToUtf8Bytes(new { Release = release, Signature = by.SignData(release, HashAlgorithmName.SHA256) });
        }
        var now = new Version(1, 2, 0, 0);
        Assert.Equal("1.2.1", Update.Newer(Feed(ours, "1.2.1"), key, now)?.Version);
        Assert.Null(Update.Newer(Feed(ours, "1.2.0"), key, now));
        Assert.Null(Update.Newer(Feed(ours, "1.1.9"), key, now));
        Assert.Throws<InvalidDataException>(() => Update.Newer(Feed(other, "9.0.0"), key, now));

        var root = Directory.CreateTempSubdirectory();
        try
        {
            var ticket = Guid.NewGuid().ToString("N");
            var feed = Path.Combine(root.CreateSubdirectory(ticket).FullName, "latest.json");
            File.WriteAllBytes(feed, Feed(ours, "1.2.1"));
            Assert.Equal("1.2.1", Update.Staged(root.FullName, "1.2.1", ticket, key, now)?.Version);
            Assert.Null(Update.Staged(root.FullName, "1.2.1", "../", key, now));
            Assert.Null(Update.Staged(root.FullName, "1.2.2", ticket, key, now));
            Assert.Null(Update.Staged(root.FullName, "1.2.1", ticket, key, new Version(1, 2, 1)));
            File.WriteAllBytes(feed, Feed(other, "1.2.1"));
            Assert.Throws<InvalidDataException>(() => Update.Staged(root.FullName, "1.2.1", ticket, key, now));
        }
        finally { root.Delete(true); }
    }
}

public class TextAndHealthTests
{
    static readonly State On = new(true, Phase.On, true, false, "דנה", "high", false, null);

    [Fact]
    public void Level_and_removal_come_before_on()
    {
        Assert.Equal("status.on", Sentence.For(On).Key);
        Assert.Equal("status.unfiltered", Sentence.For(On with { Level = "none", Trusted = false }).Key);
        Assert.Equal("status.blocked", Sentence.For(On with { Level = "blocked" }).Key);
        Assert.Equal("status.removed", Sentence.For(On with { Removed = true }).Key);
        Assert.Equal(Texts.Get("level.unknown"), Sentence.Level("medium"));
    }

    [Fact]
    public void Both_languages_have_the_same_texts() =>
        Assert.Equal(Texts.All("en").Keys.Order(), Texts.All("he").Keys.Order());

    [Fact]
    public void Only_a_fresh_answer_from_a_ready_filter_counts()
    {
        var (nonce, now) = (new string('a', 32), DateTimeOffset.FromUnixTimeSeconds(1_800_000_000));
        string Answer(string n = "", string ready = "true", long time = 1_800_000_000, string ipv4 = "filtered") =>
            $$"""{"schema":1,"nonce":"{{(n == "" ? nonce : n)}}","ready":{{ready}},"runtime_manifest":"{{new string('b', 64)}}","timestamp":{{time}},"coverage":{"ipv4":"{{ipv4}}","ipv6":"blocked"} }""";
        Assert.True(Health.Valid(Answer(), nonce, now));
        foreach (var bad in new[] { Answer(n: "x"), Answer(ready: "false"), Answer(time: 1_799_999_900), Answer(ipv4: "open"), "{}", "[]", "<html>" })
            Assert.False(Health.Valid(bad, nonce, now), bad);
    }

    [Fact]
    public void OnlyTheFiltersOwnRevocationListIsKept()
    {
        using var key = System.Security.Cryptography.RSA.Create(2048);
        using var other = System.Security.Cryptography.RSA.Create(2048);
        X509Certificate2 Make(System.Security.Cryptography.RSA with)
        {
            var request = new CertificateRequest("CN=filter", with, System.Security.Cryptography.HashAlgorithmName.SHA256, System.Security.Cryptography.RSASignaturePadding.Pkcs1);
            request.CertificateExtensions.Add(new X509BasicConstraintsExtension(true, false, 0, true));
            request.CertificateExtensions.Add(new X509SubjectKeyIdentifierExtension(request.PublicKey, false));
            return request.Create(request.SubjectName, X509SignatureGenerator.CreateForRSA(with, System.Security.Cryptography.RSASignaturePadding.Pkcs1),
                DateTimeOffset.UtcNow.AddDays(-1), DateTimeOffset.UtcNow.AddDays(9), [0x01, 0x00]).CopyWithPrivateKey(with);
        }
        byte[] List(X509Certificate2 by) => new CertificateRevocationListBuilder().Build(by, 1, DateTimeOffset.UtcNow.AddDays(5),
            System.Security.Cryptography.HashAlgorithmName.SHA256, System.Security.Cryptography.RSASignaturePadding.Pkcs1);
        using var ours = Make(key);
        using var theirs = Make(other);
        Assert.EndsWith("/mitmproxy-256.crl", Revocations.Address(ours.ExportCertificatePem()));
        Assert.True(Revocations.Signed(ours.ExportCertificatePem(), List(ours)));
        Assert.False(Revocations.Signed(ours.ExportCertificatePem(), List(theirs)));  // the same name, another key
        Assert.False(Revocations.Signed(ours.ExportCertificatePem(), [1, 2, 3]));
    }
}
