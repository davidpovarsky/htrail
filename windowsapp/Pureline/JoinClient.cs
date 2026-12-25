using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Reflection;
using System.Text.Json.Serialization;

namespace Pureline;

public sealed record Joined(
    [property: JsonPropertyName("address")] string Address, [property: JsonPropertyName("token")] string Token,
    [property: JsonPropertyName("dns")] string Dns, [property: JsonPropertyName("endpoint")] string Endpoint,
    [property: JsonPropertyName("server_public_key")] string ServerPublicKey,
    [property: JsonPropertyName("certificate")] string Certificate,
    [property: JsonPropertyName("allowed_ips")] string[] AllowedIps);

public sealed record Membership(string Token, string Certificate, string Person, string Level);

/// <summary>A failure with a text for the person; Key is an entry in Texts.</summary>
public sealed class PurelineException(string key) : Exception(key) { public string Key => Message; }

/// <summary>Settings of the build, from Pureline.csproj.</summary>
public static class Build
{
    public static string? Value(string key) => typeof(Build).Assembly.GetCustomAttributes<AssemblyMetadataAttribute>().FirstOrDefault(a => a.Key == key)?.Value;
}

/// <summary>Talks to the join service (server/pureline-devices/service.py). See docs/PLATFORM_APPS.md.</summary>
public sealed class JoinClient : IDisposable
{
    sealed record Device([property: JsonPropertyName("person")] string Person, [property: JsonPropertyName("level")] string Level);
    sealed record Refusal([property: JsonPropertyName("error")] string Error);

    readonly HttpClient http;

    public JoinClient(string? address, HttpMessageHandler? handler = null)
    {
        // Only HTTPS: the answer holds the certificate this PC is asked to trust.
        var allowed = Uri.TryCreate(address, UriKind.Absolute, out var url) && url.Scheme == "https";
#if DEBUG
        allowed = allowed || url is { Scheme: "http", Host: "127.0.0.1" };
#endif
        if (!allowed) throw new PurelineException("join.notOpen");
        http = new HttpClient(handler ?? new SocketsHttpHandler()) { BaseAddress = url, Timeout = TimeSpan.FromSeconds(15) };
    }

    public static string? Address => Build.Value("JoinUrl");
    public static JoinClient Configured() => new(Address);
    public static JoinClient Configured(HttpMessageHandler handler) => new(Address, handler);
    public void Dispose() => http.Dispose();

    public static string Clean(string code) => new(code.ToUpperInvariant().Where(char.IsAsciiLetterOrDigit).ToArray());

    public Task<Joined> Join(string code, string publicKey, string name) => Send<Joined>(HttpMethod.Post, "/v1/enroll",
        null, new { code = Clean(code), public_key = publicKey, name = name[..Math.Min(name.Length, 60)], platform = "windows" });

    public async Task<(string Person, string Level)> Read(string token)
    {
        var device = await Send<Device>(HttpMethod.Get, "/v1/device", token);
        return (device.Person, device.Level);
    }

    public Task Leave(string token) => Send<object>(HttpMethod.Delete, "/v1/device", token);

    async Task<T> Send<T>(HttpMethod method, string path, string? token, object? body = null)
    {
        using var request = new HttpRequestMessage(method, path);
        if (token != null) request.Headers.Authorization = new("Bearer", token);
        if (body != null)
        {
            request.Content = JsonContent.Create(body);
            await request.Content.LoadIntoBufferAsync();  // the service needs a Content-Length
        }
        try
        {
            using var answer = await http.SendAsync(request);
            if (answer.StatusCode == HttpStatusCode.Unauthorized) throw new PurelineException("join.removed");
            if (answer.StatusCode == HttpStatusCode.BadRequest)
                throw new PurelineException((await answer.Content.ReadFromJsonAsync<Refusal>())?.Error == "bad_code" ? "join.badCode" : "join.rejected");
            if (!answer.IsSuccessStatusCode) throw new PurelineException("join.unreachable");
            return await answer.Content.ReadFromJsonAsync<T>() ?? throw new PurelineException("join.rejected");
        }
        catch (System.Text.Json.JsonException) { throw new PurelineException("join.rejected"); }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException or System.IO.IOException)
        {
            throw new PurelineException("join.unreachable");
        }
    }
}
