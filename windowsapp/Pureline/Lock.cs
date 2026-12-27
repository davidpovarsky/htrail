using System.Security.Cryptography;

namespace Pureline;

/// <summary>A code chosen on this PC. While it is set, filtering cannot be turned off or removed without it.</summary>
public sealed record CodeLock(byte[] Salt, byte[] Hash, int Wrong = 0, DateTime Until = default,
    long? UntilTick = null, Membership? Backup = null)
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
    public CodeLock AfterWrong(DateTime now) => AfterWrong(now, Environment.TickCount64);

    internal CodeLock AfterWrong(DateTime now, long tick)
    {
        var next = this with { Wrong = Wrong + 1 };
        return next.Wrong < Free ? next : next with { Until = now.AddMilliseconds(next.Delay), UntilTick = tick + next.Delay };
    }

    long Delay => 60_000L * Math.Min(60, 1 << Math.Clamp(Wrong - Free, 0, 6));

    // Uptime survives a service restart and ignores changes to the calendar. Bound older locks and a reset uptime once.
    internal CodeLock Resume(DateTime now, long tick)
    {
        if (Until == default) return this;
        var end = UntilTick ?? tick + Math.Max(0, (long)(Until - now).TotalMilliseconds);
        return this with { UntilTick = Math.Min(end, tick + Delay) };
    }

    internal bool Waiting(long tick) => Until != default && UntilTick > tick;

    static byte[] Derive(string code, byte[] salt) => Rfc2898DeriveBytes.Pbkdf2(code, salt, 200_000, HashAlgorithmName.SHA256, 32);
}
