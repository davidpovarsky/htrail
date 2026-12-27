using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;

namespace Pureline;

/// <summary>What a release says about itself, signed with a key that is not on the update server.</summary>
public sealed record Release(string Version, string Url, string Sha256);

/// <summary>Fetches a newer version, checks it, and lets it install itself. Runs in the background service.</summary>
public static class Update
{
    sealed record Signed(byte[] Release, byte[] Signature);
    const long Largest = 400L << 20;
    static readonly string Folder = Path.Combine(Store.Folder, "update");
    internal static readonly string Inbox = Path.Combine(Store.Folder, "installer");
    static readonly SemaphoreSlim installing = new(1, 1);

    public static Version Current => typeof(Update).Assembly.GetName().Version!;

    public static async Task Watch(CancellationToken stop)
    {
        // Both come from the build. Without them there is nowhere safe to take updates from.
        if (Build.Value("UpdateUrl") is not { Length: > 0 } url || Build.Value("UpdateKey") is not { Length: > 0 } key) return;
#if DEBUG
        var (first, every) = (TimeSpan.FromSeconds(5), TimeSpan.FromSeconds(10));
#else
        var (first, every) = (TimeSpan.FromMinutes(5), TimeSpan.FromHours(6));
#endif
        for (var wait = first; ; wait = every)
        {
            await Task.Delay(wait, stop);
            if (!await installing.WaitAsync(0, stop)) continue;
            try { await Check(url, Convert.FromBase64String(key), stop); }
            catch (Exception error) when (error is not OperationCanceledException || !stop.IsCancellationRequested) { Log.Write(error); }
            finally { installing.Release(); }
        }
    }

    static async Task Check(string url, byte[] key, CancellationToken stop)
    {
        using var http = new HttpClient { Timeout = TimeSpan.FromMinutes(20) };
        if (Newer(await http.GetByteArrayAsync(url, stop), key, Current) is not { } release) return;
        // One failed version is not tried again and again; the next one is.
        var tried = Path.Combine(Store.Folder, "update-tried");
        if (File.Exists(tried) && File.ReadAllText(tried) == release.Version) return;

        if (Directory.Exists(Folder)) Directory.Delete(Folder, true);
        Directory.CreateDirectory(Folder);
        var package = Path.Combine(Folder, "package.zip");
        using (var answer = await http.GetAsync(release.Url, HttpCompletionOption.ResponseHeadersRead, stop))
        {
            answer.EnsureSuccessStatusCode();
            if (answer.Content.Headers.ContentLength is not (> 0 and < Largest)) throw new InvalidDataException("package size");
            await using var file = File.Create(package);
            await answer.Content.CopyToAsync(file, stop);
        }
        await Apply(release, package, stop);
    }

    // Only an elevated installer can stage files here. The pipe identifies its directory, never an executable or a key.
    internal static Release? Staged(string root, string? version, string? ticket, byte[] key, Version current)
    {
        if (!Guid.TryParseExact(ticket, "N", out var id) || id.ToString("N") != ticket) return null;
        var feed = File.ReadAllBytes(Path.Combine(root, ticket, "latest.json"));
        var release = Newer(feed, key, current);
        return release?.Version == version ? release : null;
    }

    internal static async Task<string> FromInstaller(string? version, string? ticket, CancellationToken stop)
    {
        if (Build.Value("UpdateKey") is not { Length: > 0 } key) return "no update key";
        if (!await installing.WaitAsync(TimeSpan.FromSeconds(5), stop)) return "another update is running";
        try
        {
            if (Staged(Inbox, version, ticket, Convert.FromBase64String(key), Current) is not { } release) return "wrong version or ticket";
            await Apply(release, Path.Combine(Inbox, ticket!, "package.zip"), stop);
            return "accepted";
        }
        catch (Exception error) { Log.Write(error); return $"installer failed: {error.GetType().Name} {error.HResult:x8}"; }
        finally { installing.Release(); }
    }

    internal static async Task Verify(Stream file, Release release, CancellationToken stop)
    {
        if (file.Length is not (> 0 and < Largest) ||
            !Convert.ToHexString(await SHA256.HashDataAsync(file, stop)).Equals(release.Sha256, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("package hash");
        file.Position = 0;
    }

    static async Task Apply(Release release, string package, CancellationToken stop)
    {
        await using var file = File.OpenRead(package);
        await Verify(file, release, stop);
        var files = Path.Combine(Folder, "files");
        if (Directory.Exists(files)) Directory.Delete(files, true);
        ZipFile.ExtractToDirectory(file, files);
        if (AssemblyName.GetAssemblyName(Path.Combine(files, "Pureline.dll")).Version!.ToString(3) != release.Version)
            throw new InvalidDataException("package version");
        // It stops this service, puts itself in its place, and goes back to this version if it does not work.
        var start = new ProcessStartInfo(Path.Combine(files, "Pureline.exe"), "--install") { UseShellExecute = false, CreateNoWindow = true };
        Launch(Path.Combine(Store.Folder, "update-tried"), release.Version, () => Process.Start(start)!.Dispose());
    }

    internal static void Launch(string tried, string version, Action start)
    {
        start();
        Store.Write(tried, System.Text.Encoding.UTF8.GetBytes(version));
    }

    /// <summary>Null unless the signature is ours and the version is higher: an old signed release must not come back.</summary>
    public static Release? Newer(byte[] feed, byte[] key, Version current)
    {
        var signed = JsonSerializer.Deserialize<Signed>(feed) ?? throw new InvalidDataException("feed");
        using var check = ECDsa.Create();
        check.ImportSubjectPublicKeyInfo(key, out _);
        if (!check.VerifyData(signed.Release, signed.Signature, HashAlgorithmName.SHA256)) throw new InvalidDataException("feed signature");
        var release = JsonSerializer.Deserialize<Release>(signed.Release)!;
        return new Version(Version.Parse(release.Version).ToString(3)) > new Version(current.ToString(3)) ? release : null;
    }
}
