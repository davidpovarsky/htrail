using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;

namespace Pureline;

/// <summary>Asks the filter itself, through the tunnel. The address is reserved and exists nowhere else.</summary>
public static class Health
{
    static readonly HttpClient Http = new(new SocketsHttpHandler
    {
        UseProxy = false, AllowAutoRedirect = false,
        PooledConnectionLifetime = TimeSpan.Zero,  // a connection from before a reconnect would hang
    }) { Timeout = TimeSpan.FromSeconds(8), MaxResponseContentBufferSize = 512 };

    public static async Task<bool> Ready()
    {
        var nonce = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16));
        try
        {
            using var answer = await Http.GetAsync($"http://192.0.2.2/.well-known/pureline/health?nonce={nonce}");
            return (int)answer.StatusCode == 200 && answer.Headers.CacheControl?.NoStore == true
                && Valid(await answer.Content.ReadAsStringAsync(), nonce, DateTimeOffset.UtcNow);
        }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException or System.IO.IOException) { return false; }
    }

    public static bool Valid(string text, string nonce, DateTimeOffset now)
    {
        try
        {
            using var json = JsonDocument.Parse(text);
            var root = json.RootElement;
            var manifest = root.GetProperty("runtime_manifest").GetString();
            return root.GetProperty("schema").GetInt32() == 1 && root.GetProperty("nonce").GetString() == nonce
                && root.GetProperty("ready").GetBoolean()
                && manifest?.Length == 64 && manifest.All(char.IsAsciiHexDigitLower)
                && Math.Abs(now.ToUnixTimeSeconds() - root.GetProperty("timestamp").GetInt64()) <= 15
                && root.GetProperty("coverage").GetProperty("ipv4").GetString() == "filtered";
        }
        catch (Exception error) when (error is JsonException or KeyNotFoundException or InvalidOperationException or FormatException) { return false; }
    }
}
