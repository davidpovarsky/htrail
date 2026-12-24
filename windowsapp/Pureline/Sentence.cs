using System.Globalization;
using System.Text.Json;

namespace Pureline;

public static class Texts
{
    public static bool Hebrew { get; set; } = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "he";
    static readonly Dictionary<string, string> He = Load("he"), En = Load("en");

    public static string Get(string key) => (Hebrew ? He : En).GetValueOrDefault(key, key);
    internal static IReadOnlyDictionary<string, string> All(string language) => language == "he" ? He : En;

    static Dictionary<string, string> Load(string language)
    {
        using var file = typeof(Texts).Assembly.GetManifestResourceStream(language + ".json")!;
        return JsonSerializer.Deserialize<Dictionary<string, string>>(file)!;
    }
}

public enum Mark { On, Wait, Attention, Off, Plus }

/// <summary>The one sentence on screen. "On" only when pictures are really checked. Order as in docs/PLATFORM_APPS.md.</summary>
public sealed record Sentence(string Key, Mark Mark)
{
    public string Title => Texts.Get(Key + ".title");
    public string Detail => Texts.Get(Key + ".detail");

    public static Sentence For(State state)
    {
        if (state.Removed) return new("status.removed", Mark.Attention);
        var connected = state.Phase is Phase.On or Phase.Checking or Phase.Unconfirmed;
        if (connected && state.Level == "none") return new("status.unfiltered", Mark.Off);
        if (connected && state.Level == "blocked") return new("status.blocked", Mark.Off);
        return state.Phase switch
        {
            Phase.On when !state.Trusted => new("status.approval", Mark.Attention),
            Phase.On => new("status.on", Mark.On),
            Phase.Checking => new("status.checking", Mark.Wait),
            Phase.Unconfirmed => new("status.unconfirmed", Mark.Attention),
            Phase.Connecting => new("status.connecting", Mark.Wait),
            Phase.Failed => new("status.failed", Mark.Attention),
            _ => new("status.off", Mark.Off),
        };
    }

    public static string Level(string level) => Texts.Get(level is "high" or "none" or "blocked" ? "level." + level : "level.unknown");
}
