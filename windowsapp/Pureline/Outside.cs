using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Pureline;

/// <summary>What the account said about this PC, asked around the tunnel. For names the membership it belongs to.</summary>
public sealed record Report(string For, DateTime Time, bool Removed, string Person, string Level)
{
    public static string Mark(string token) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(token)), 0, 8);
    public bool Fresh(string token) => For == Mark(token) && (DateTime.UtcNow - Time).Duration() < TimeSpan.FromSeconds(90);
}

/// <summary>
/// Runs inside the tunnel's own process, the only one WireGuard's firewall lets out beside the tunnel. A removed or
/// blocked PC gets no answers through the tunnel, so without this it would never learn that it was removed or opened again.
/// </summary>
public static class Outside
{
    static readonly string ReportFile = Path.Combine(Store.Folder, "account.json"), AddressFile = Path.Combine(Store.Folder, "address");

    public static Report? Last()
    {
        try { return JsonSerializer.Deserialize<Report>(File.ReadAllBytes(ReportFile)); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException) { return null; }
    }

    public static async Task Watch()
    {
        var vault = new Vault();
        while (true)
        {
            try { if (vault.Load() is { } member) await Ask(member.Token); }
            catch (Exception error) { Log.Write(error); }  // the tunnel in this process must go on
            await Task.Delay(TimeSpan.FromSeconds(20));
        }
    }

    static async Task Ask(string token)
    {
        Report report;
        try
        {
            using var service = JoinClient.Configured(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false, ConnectCallback = Connect });
            var (person, level) = await service.Read(token);
            report = new(Report.Mark(token), DateTime.UtcNow, false, person, level);
        }
        catch (PurelineException refused) when (refused.Key == "join.removed") { report = new(Report.Mark(token), DateTime.UtcNow, true, "", ""); }
        catch (PurelineException) { return; }  // offline: the earlier report grows old by itself
        Store.Write(ReportFile, JsonSerializer.SerializeToUtf8Bytes(report));
    }

    /// <summary>Before the tunnel starts: a blocked PC cannot look names up afterwards.</summary>
    public static void Remember()
    {
        try { Lookup(new Uri(JoinClient.Address ?? "").Host, CancellationToken.None).GetAwaiter().GetResult(); }
        catch (Exception error) when (error is UriFormatException or SocketException or OperationCanceledException or IOException) { }
    }

    static async Task<IPAddress> Lookup(string host, CancellationToken stop)
    {
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(stop);
        limit.CancelAfter(TimeSpan.FromSeconds(3));
        var found = (await Dns.GetHostAddressesAsync(host, AddressFamily.InterNetwork, limit.Token))[0];
        Store.Write(AddressFile, Encoding.ASCII.GetBytes(found.ToString()));
        return found;
    }

    static async ValueTask<Stream> Connect(SocketsHttpConnectionContext context, CancellationToken stop)
    {
        IPAddress address;
        try { address = await Lookup(context.DnsEndPoint.Host, stop); }
        // An old address is safe to try: the connection still has to prove the name with its certificate.
        catch (Exception error) when (error is SocketException or OperationCanceledException) { address = IPAddress.Parse(File.ReadAllText(AddressFile)); }
        foreach (var network in Networks(address))
        {
            var socket = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
            try
            {
                // IP_UNICAST_IF: this network card and its own way out, not the tunnel's route.
                if (network > 0) socket.SetSocketOption(SocketOptionLevel.IP, (SocketOptionName)31, IPAddress.HostToNetworkOrder(network));
                using var limit = CancellationTokenSource.CreateLinkedTokenSource(stop);
                limit.CancelAfter(TimeSpan.FromSeconds(4));
                await socket.ConnectAsync(address, context.DnsEndPoint.Port, limit.Token);
                return new NetworkStream(socket, ownsSocket: true);
            }
            catch (Exception error) when (error is SocketException or OperationCanceledException) { socket.Dispose(); }
        }
        throw new IOException("no way out");
    }

    static IEnumerable<int> Networks(IPAddress address) => IPAddress.IsLoopback(address) ? [0] :
        NetworkInterface.GetAllNetworkInterfaces()
            .Where(n => n.OperationalStatus == OperationalStatus.Up && n.Name != "Pureline" && n.Supports(NetworkInterfaceComponent.IPv4)
                && n.GetIPProperties().GatewayAddresses.Any(g => g.Address.AddressFamily == AddressFamily.InterNetwork && !g.Address.Equals(IPAddress.Any)))
            .Select(n => n.GetIPProperties().GetIPv4Properties().Index);
}
