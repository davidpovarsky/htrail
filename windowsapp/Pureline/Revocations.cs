using System.IO;
using System.Net.Http;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Security.Cryptography.X509Certificates;

namespace Pureline;

/// <summary>Keeps the filter's signed (empty) list of revoked certificates in Windows.
/// The filter's certificates do not say where such a list is, and without one Windows' own curl and other
/// programs that insist on the check refuse every page. Windows also accepts a list it already holds.</summary>
public static partial class Revocations
{
    const uint X509 = 1, LocalMachine = 0x20000, IssuedBy = 1, CheckIssuerAndSignature = 3, Newer = 6;
    static readonly nint Memory = 2, System_ = 10;

    [LibraryImport("crypt32.dll", SetLastError = true)]
    private static partial nint CertOpenStore(nint provider, uint encoding, nint none, uint flags, [MarshalAs(UnmanagedType.LPWStr)] string? name);
    [LibraryImport("crypt32.dll")]
    private static partial int CertCloseStore(nint store, uint flags);
    [LibraryImport("crypt32.dll", SetLastError = true)]
    private static partial int CertAddEncodedCRLToStore(nint store, uint encoding, byte[] list, int size, uint how, nint none);
    [LibraryImport("crypt32.dll")]
    private static partial nint CertFindCRLInStore(nint store, uint encoding, uint flags, uint type, nint issuer, nint previous);
    [LibraryImport("crypt32.dll")]
    private static partial int CertDeleteCRLFromStore(nint list);

    public static async Task Watch(IVault vault, ICertificates certificates, CancellationToken stop)
    {
        // The filter signs a new list, good for some days, whenever it starts.
        using var http = new HttpClient(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false, PooledConnectionLifetime = TimeSpan.Zero })
            { Timeout = TimeSpan.FromSeconds(10), MaxResponseContentBufferSize = 64 * 1024 };
        var read = DateTime.MinValue;
        while (!stop.IsCancellationRequested)
        {
            await Task.Delay(TimeSpan.FromSeconds(5), stop);
            try
            {
                if (vault.Load() is not { } member || !certificates.Trusted(member.Certificate)) continue;
                if (DateTime.UtcNow - read < TimeSpan.FromHours(6) && Held(member.Certificate)) continue;
                if (!await Health.Ready()) continue;  // only from the filter itself
                if (Keep(member.Certificate, await http.GetByteArrayAsync(Address(member.Certificate), stop))) read = DateTime.UtcNow;
            }
            catch (Exception error) when (error is HttpRequestException or OperationCanceledException or IOException) { }
            catch (Exception error) { Log.Write(error); }
        }
    }

    /// <summary>The filter answers this path itself on any address, so example.com is never contacted.</summary>
    public static string Address(string pem)
    {
        using var ours = X509Certificate2.CreateFromPem(pem);
        return $"http://example.com/mitmproxy-{new BigInteger(ours.SerialNumberBytes.Span, isUnsigned: true, isBigEndian: true)}.crl";
    }

    /// <summary>Whether the list is signed by this certificate; anything else is not kept.</summary>
    public static bool Signed(string pem, byte[] list) => In(Memory, 0, null, store =>
        CertAddEncodedCRLToStore(store, X509, list, list.Length, Newer, 0) != 0 && Find(store, pem) is var found && found != 0 && Free(found));

    static bool Keep(string pem, byte[] list) => Signed(pem, list) && In(System_, LocalMachine, "CA", store =>
        CertAddEncodedCRLToStore(store, X509, list, list.Length, Newer, 0) != 0 || Held(pem));  // refused when the same one is there

    static bool Held(string pem) => In(System_, LocalMachine, "CA", store => Find(store, pem) is var found && found != 0 && Free(found));

    public static void Remove(string pem) => In(System_, LocalMachine, "CA", store =>
    {
        while (Find(store, pem) is var found && found != 0) if (CertDeleteCRLFromStore(found) == 0) return false;
        return true;
    });

    static nint Find(nint store, string pem)
    {
        using var ours = X509Certificate2.CreateFromPem(pem);
        return CertFindCRLInStore(store, X509, CheckIssuerAndSignature, IssuedBy, ours.Handle, 0);
    }

    [LibraryImport("crypt32.dll")]
    private static partial int CertFreeCRLContext(nint list);
    static bool Free(nint list) => CertFreeCRLContext(list) != 0;

    static bool In(nint provider, uint flags, string? name, Func<nint, bool> action)
    {
        var store = CertOpenStore(provider, 0, 0, flags, name);
        if (store == 0) throw new System.ComponentModel.Win32Exception();
        try { return action(store); } finally { _ = CertCloseStore(store, 0); }
    }
}
