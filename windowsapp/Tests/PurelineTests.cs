using System.Diagnostics;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using Pureline;
using Xunit;

namespace Tests;

sealed class FakeTunnel : ITunnel
{
    public string? Configuration;
    public bool Refuses;
    public TunnelState State { get; set; }
    public (string, string) NewKeys() => (Convert.ToBase64String(new byte[32]), Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)));
    public void Install(string configuration) { if (Refuses) throw new InvalidOperationException(); Configuration = configuration; }
    public void Start() => State = TunnelState.Running;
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

sealed class FakeVault : IVault { public Membership? Value; public Membership? Load() => Value; public void Save(Membership? value) => Value = value; }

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
        Assert.Contains("AllowedIPs = 0.0.0.0/0, ::/0", tunnel.Configuration);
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
}
