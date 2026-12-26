using System.Security.Cryptography;

namespace Pureline;

/// <summary>A code chosen on this PC. While it is set, filtering cannot be turned off or removed without it.</summary>
public sealed record CodeLock(byte[] Salt, byte[] Hash, int Wrong = 0, DateTime Until = default)
{
    public const int Shortest = 4;
    const int Free = 5;

    public static CodeLock Create(string code)
    {
        if (code.Length is < Shortest or > 64) throw new PurelineException("lock.short");
        var salt = RandomNumberGenerator.GetBytes(16);
        return new(salt, Derive(code, salt));
    }

    public bool Opens(string code) => CryptographicOperations.FixedTimeEquals(Derive(code, Salt), Hash);

    /// <summary>Kept on disk, so a restart does not give new guesses. After five: 1 minute, then twice as long, up to an hour.</summary>
    public CodeLock AfterWrong(DateTime now) => this with
    {
        Wrong = Wrong + 1,
        Until = Wrong + 1 < Free ? default : now.AddMinutes(Math.Min(60, 1 << Math.Min(6, Wrong + 1 - Free))),
    };

    static byte[] Derive(string code, byte[] salt) => Rfc2898DeriveBytes.Pbkdf2(code, salt, 200_000, HashAlgorithmName.SHA256, 32);
}
