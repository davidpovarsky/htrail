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

    // The installer can supply a package, never a command or the key that vouches for it.
    internal static async Task<bool> FromInstaller(string? version, CancellationToken stop)
    {
        if (Build.Value("UpdateKey") is not { Length: > 0 } key || !await installing.WaitAsync(TimeSpan.FromSeconds(5), stop)) return false;
        try
        {
            var feed = File.ReadAllBytes(Path.Combine(Inbox, "latest.json"));
            if (Newer(feed, Convert.FromBase64String(key), Current) is not { } release || release.Version != version) return false;
            await Apply(release, Path.Combine(Inbox, "package.zip"), stop);
            return true;
        }
        catch (Exception error) { Log.Write(error); return false; }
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
        File.WriteAllText(Path.Combine(Store.Folder, "update-tried"), release.Version);
        // It stops this service, puts itself in its place, and goes back to this version if it does not work.
        Process.Start(new ProcessStartInfo(Path.Combine(files, "Pureline.exe"), "--install") { UseShellExecute = false, CreateNoWindow = true })!.Dispose();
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
