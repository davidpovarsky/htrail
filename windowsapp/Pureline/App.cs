using System.Windows;
using System.Windows.Media;
using Microsoft.Win32;
using Forms = System.Windows.Forms;

namespace Pureline;

/// <summary>The window and the icon near the clock. Closing the window leaves the icon; filtering needs neither.</summary>
public sealed class App : Application
{
    public static int Open(string[] arguments)
    {
#if DEBUG
        if (arguments is ["--preview", ..]) return Preview.Run(arguments);
#endif
        var quiet = arguments is ["--quiet"];  // at sign-in: only the icon
        using var single = new System.Threading.Mutex(true, @"Local\Pureline.Window", out var first);
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\Pureline.Show");
        if (!first) { if (!quiet) show.Set(); return 0; }

        var app = new App { ThemeMode = ThemeMode.System, ShutdownMode = ShutdownMode.OnExplicitShutdown };
        var window = new HomeWindow();
        void Bring() { window.Show(); window.WindowState = WindowState.Normal; window.Activate(); }
        ThreadPool.RegisterWaitForSingleObject(show, (_, _) => app.Dispatcher.BeginInvoke(Bring), null, -1, false);

        using var icon = new Forms.NotifyIcon { Text = "Pureline", Icon = StatusMark.TrayIcon(Mark.Off), Visible = true };
        var menu = new Forms.ContextMenuStrip { RightToLeft = Texts.Hebrew ? Forms.RightToLeft.Yes : Forms.RightToLeft.No };
        var title = menu.Items.Add("Pureline");
        title.Enabled = false;
        menu.Items.Add(new Forms.ToolStripSeparator());
        menu.Items.Add(Texts.Get("menu.open"), null, (_, _) => Bring());
        menu.Items.Add(Texts.Get("menu.quit"), null, (_, _) => app.Shutdown());
        icon.ContextMenuStrip = menu;
        icon.MouseClick += (_, click) => { if (click.Button == Forms.MouseButtons.Left) Bring(); };
        window.Closing += (_, closing) => { closing.Cancel = true; window.Hide(); };
        window.StateShown += sentence =>
        {
            title.Text = sentence.Title;
            icon.Text = $"Pureline: {sentence.Title}"[..Math.Min(63, 10 + sentence.Title.Length)];
            var old = icon.Icon;
            icon.Icon = StatusMark.TrayIcon(sentence.Mark);
            old?.Dispose();
        };
        (string Program, bool Quiet)? newer = null;
        window.Updated += program => { newer = (program, !window.IsVisible); app.Shutdown(); };
        if (quiet) window.Watch(); else window.Show();
        var result = app.Run();
        if (newer is { } next)
        {
            // The old files are about to go. The name must be free first, or the new window would only wake this one.
            single.Dispose();
            icon.Visible = false;
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(next.Program, next.Quiet ? "--quiet" : "") { UseShellExecute = false })?.Dispose();
        }
        return result;
    }
}

public static class Look
{
    public static bool Dark
    {
        get
        {
#pragma warning disable WPF0001
            var mode = Application.Current.ThemeMode;
            if (mode != ThemeMode.System) return mode == ThemeMode.Dark;
#pragma warning restore WPF0001
            using var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize");
            return key?.GetValue("AppsUseLightTheme") is 0;
        }
    }

    public static Color Accent => Dark ? Rgb(0x73C7A6) : Rgb(0x1F5C4A);
    public static Color OnAccent => Dark ? Colors.Black : Colors.White;
    public static Color Attention => Dark ? Rgb(0xF2B35E) : Rgb(0x9A5B00);
    public static Color Quiet => Dark ? Rgb(0xA8ADAA) : Rgb(0x5C6360);
    public static Color Text => Dark ? Rgb(0xF3F5F4) : Rgb(0x1B1F1D);
    public static Color Panel => Dark ? Color.FromArgb(0x14, 255, 255, 255) : Color.FromArgb(0x0C, 0, 0, 0);

    public static SolidColorBrush Brush(Color color) { var b = new SolidColorBrush(color); b.Freeze(); return b; }
    static Color Rgb(int value) => Color.FromRgb((byte)(value >> 16), (byte)(value >> 8), (byte)value);
}
