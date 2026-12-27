#if DEBUG
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Pureline;

/// <summary>Pictures of every state, without a service: --preview FOLDER. The window stays outside the screen.</summary>
public static class Preview
{
    public static int Run(string[] arguments)
    {
        var folder = Directory.CreateDirectory(arguments.ElementAtOrDefault(1) ?? "preview").FullName;
        var app = new App { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        var on = new State(true, Phase.On, true, false, "דנה", "high", false, null, OffersApps: true);
        var states = new (string, State?)[]
        {
            ("setup", null), ("join", on with { Joined = false }), ("badcode", on with { Joined = false, Error = "join.badCode" }),
            ("approval", on with { Trusted = false }), ("on", on), ("off", on with { Phase = Phase.Off }), ("unconfirmed", on with { Phase = Phase.Unconfirmed }),
            ("unfiltered", on with { Level = "none" }), ("blocked", on with { Level = "blocked" }), ("removed", on with { Removed = true }),
            ("locked", on with { Locked = true }), ("lock", on), ("unlock", on with { Locked = true, Error = "lock.wrong" }),
        };
        foreach (var dark in new[] { false, true })
            foreach (var hebrew in new[] { true, false })
            {
                app.ThemeMode = dark ? ThemeMode.Dark : ThemeMode.Light;
                Texts.Hebrew = hebrew;
                foreach (var (name, state) in states)
                {
                    var window = new HomeWindow(live: false) { WindowStartupLocation = WindowStartupLocation.Manual, Left = -4000, Top = 0, ShowInTaskbar = false, ShowActivated = false };
                    if (name is "lock" or "unlock") window.Show(name);
                    window.Render(state, installed: false);
                    window.Show();
                    window.UpdateLayout();
                    window.Dispatcher.Invoke(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
                    Save((FrameworkElement)window.Content, dark, Path.Combine(folder, $"{name}-{(hebrew ? "he" : "en")}-{(dark ? "dark" : "light")}.png"));
                    window.Close();
                }
                var some = new AppsWindow(_ => Task.FromResult<AppsAnswer?>(null)) { WindowStartupLocation = WindowStartupLocation.Manual, Left = -4000, Top = 0, ShowActivated = false };
                UnfilteredApp App(string id, string he, string en, string? choice, bool managed = false) => new(id, new() { ["he"] = he, ["en"] = en }, choice, managed);
                some.Draw(new(new([App("instagram", "אינסטגרם", "Instagram", null), App("facebook", "פייסבוק", "Facebook", null), App("whatsapp", "וואטסאפ", "WhatsApp", "open"),
                    App("telegram", "טלגרם", "Telegram", "block"), App("maccabi", "מכבי", "Maccabi", "open", true)], "block")));
                some.Show();
                some.UpdateLayout();
                some.Dispatcher.Invoke(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
                Save((FrameworkElement)((System.Windows.Controls.ScrollViewer)some.Content).Content, dark, Path.Combine(folder, $"apps-{(hebrew ? "he" : "en")}-{(dark ? "dark" : "light")}.png"));
                some.Close();
            }
        return 0;
    }

    static void Save(FrameworkElement page, bool dark, string file)
    {
        var (width, height) = (page.ActualWidth + 56, page.ActualHeight + 56);
        var picture = new DrawingVisual();
        using (var canvas = picture.RenderOpen())
        {
            canvas.DrawRectangle(Look.Brush(dark ? Color.FromRgb(0x20, 0x20, 0x20) : Color.FromRgb(0xF3, 0xF3, 0xF3)), null, new(0, 0, width, height));
            if (page.FlowDirection == FlowDirection.RightToLeft) canvas.PushTransform(new ScaleTransform(-1, 1, width / 2, 0));
            canvas.DrawRectangle(new VisualBrush(page) { Stretch = Stretch.None }, null, new(28, 28, page.ActualWidth, page.ActualHeight));
        }
        var bitmap = new RenderTargetBitmap((int)(width * 2), (int)(height * 2), 192, 192, PixelFormats.Pbgra32);
        bitmap.Render(picture);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var output = File.Create(file);
        encoder.Save(output);
    }
}
#endif
