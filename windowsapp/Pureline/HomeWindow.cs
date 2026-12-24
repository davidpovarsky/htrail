using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace Pureline;

public sealed class HomeWindow : Window
{
    readonly StackPanel page = new() { Margin = new(28) };
    readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromSeconds(2) };
    readonly bool live;
    (State? State, bool Installed, string? Note, bool Busy, bool Dark) shown = (null, true, "never", false, false);
    string? note, question;
    bool asking;

    public event Action<Sentence>? StateShown;

    public HomeWindow(bool live = true)
    {
        this.live = live;
        Title = "Pureline";
        Width = 440;
        SizeToContent = SizeToContent.Height;
        ResizeMode = ResizeMode.CanMinimize;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        FlowDirection = Texts.Hebrew ? FlowDirection.RightToLeft : FlowDirection.LeftToRight;
        FontFamily = new("Segoe UI Variable Text, Segoe UI");
        FontSize = 14;
        Content = page;
        if (!live) return;
        timer.Tick += async (_, _) => await Ask(new("state"));
        Loaded += async (_, _) => { await Ask(new("state")); timer.Start(); };
    }

    async Task Ask(Request request)
    {
        if (asking) return;
        asking = true;
        if (request.Action != "state") { (note, question) = (null, null); Render(shown.State, shown.Installed, busy: true); }
        var state = await Pipe.Ask(request);
        asking = false;
        if (request.Action != "state") shown.Note = "changed";
        Render(state, state != null || Setup.Installed);
    }

    /// <summary>Draws again only when something changed, so typing and focus are not lost.</summary>
    public void Render(State? state, bool installed, bool busy = false)
    {
        var next = (state, installed, note ?? state?.Error, busy || state is { Busy: true }, Look.Dark);
        if (next == shown) return;
        shown = next;
        page.Children.Clear();
        page.IsEnabled = !next.Item4;
        if (state == null) Install(installed);
        else if (!state.Joined) Join();
        else if (question != null) Confirm(state);
        else Connected(state);
        if (next.Item3 is { } problem) page.Children.Add(Line(Texts.Get(problem), Look.Attention, "pureline.error"));
        StateShown?.Invoke(state is { Joined: true } ? Sentence.For(state) : new(state == null ? (installed ? "service" : "setup") : "join", Mark.Plus));
    }

    void Again() { shown.Note = "changed"; Render(shown.State, shown.Installed); }

    void Install(bool installed)
    {
        Heading(new(installed ? "service" : "setup", installed ? Mark.Attention : Mark.Plus));
        page.Children.Add(Row(Strong(Texts.Get("setup.action"), "pureline.install", async () =>
        {
            page.IsEnabled = false;
            note = await Setup.Elevate("--install") ? null : "setup.failed";
            page.IsEnabled = true;
            Again();
            await Ask(new("state"));
        })));
    }

    void Join()
    {
        Heading(new("join", Mark.Plus));
        var code = new TextBox
        {
            FontSize = 20, FontFamily = new("Cascadia Mono, Consolas"), MaxLength = 20, Margin = new(0, 6, 0, 0), Padding = new(10, 8, 10, 8),
            // Codes are Latin letters and digits also in a right-to-left window.
            FlowDirection = FlowDirection.LeftToRight, CharacterCasing = CharacterCasing.Upper,
        };
        AutomationProperties.SetAutomationId(code, "pureline.code");
        AutomationProperties.SetName(code, Texts.Get("join.code"));
        page.Children.Add(new TextBlock { Text = Texts.Get("join.code"), Foreground = Look.Brush(Look.Quiet), Margin = new(0, 20, 0, 0) });
        page.Children.Add(code);
        var join = Strong(Texts.Get("join.action"), "pureline.join", () => Ask(new("join", code.Text)));
        join.IsEnabled = false;
        join.IsDefault = true;
        code.TextChanged += (_, _) => join.IsEnabled = JoinClient.Clean(code.Text).Length == 10;
        page.Children.Add(Row(join));
        if (live) Dispatcher.BeginInvoke(() => Keyboard.Focus(code), DispatcherPriority.Input);
    }

    void Connected(State state)
    {
        Heading(Sentence.For(state));
        if (!state.Trusted && !state.Removed) page.Children.Add(Approval());
        page.Children.Add(Person(state));
        var row = new DockPanel { Margin = new(0, 22, 0, 0), LastChildFill = false };
        if (!state.Removed)
        {
            // Without filtering there is nothing to turn off, only a connection to end.
            var filters = state.Level is not ("none" or "blocked");
            var button = state.Phase switch
            {
                Phase.Off or Phase.Failed => Strong(Texts.Get(state.Phase == Phase.Failed ? "retry.action" : "on.action"), "pureline.toggle", () => Ask(new("on"))),
                Phase.Connecting => Plain(Texts.Get("cancel.action"), "pureline.toggle", () => Ask(new("off"))),
                _ when state.Level == "none" => Plain(Texts.Get("disconnect.action"), "pureline.toggle", () => Ask(new("off"))),
                _ => Plain(Texts.Get(filters ? "off.action" : "disconnect.action"), "pureline.toggle", () => Question("off")),
            };
            DockPanel.SetDock(button, Dock.Left);
            row.Children.Add(button);
        }
        var leave = Link(Texts.Get("leave.action"), "pureline.leave", () => Question("leave"));
        DockPanel.SetDock(leave, Dock.Right);
        row.Children.Add(leave);
        page.Children.Add(row);
    }

    Task Question(string about) { question = about; Again(); return Task.CompletedTask; }

    /// <summary>In the window itself: a message box would ignore the theme and the reading direction.</summary>
    void Confirm(State state)
    {
        var about = question!;
        Heading(new(about, Mark.Attention), Texts.Get(about + ".question"), Texts.Get(about + ".message"));
        var stay = Strong(Texts.Get("cancel.action"), "pureline.cancel", () => { question = null; Again(); return Task.CompletedTask; });
        stay.IsCancel = true;
        var go = Plain(Texts.Get(about == "off" && state.Level == "blocked" ? "disconnect.action" : about + ".action"), "pureline.confirm", () => Ask(new(about)));
        go.Margin = new(10, 0, 0, 0);
        page.Children.Add(Row(stay, go));
    }

    void Heading(Sentence sentence, string? title = null, string? detail = null)
    {
        page.Children.Add(StatusMark.Create(sentence.Mark, 56));
        var text = Line(title ?? sentence.Title, Look.Text, "pureline.status");
        (text.FontSize, text.FontWeight, text.FontFamily) = (26, FontWeights.SemiBold, new("Segoe UI Variable Display, Segoe UI"));
        AutomationProperties.SetHeadingLevel(text, AutomationHeadingLevel.Level1);
        AutomationProperties.SetLiveSetting(text, AutomationLiveSetting.Polite);
        page.Children.Add(text);
        var small = Line(detail ?? sentence.Detail, Look.Quiet, "pureline.detail");
        small.Margin = new(0, 4, 0, 0);
        page.Children.Add(small);
    }

    Border Approval()
    {
        var box = new StackPanel();
        box.Children.Add(new TextBlock { Text = Texts.Get("approval.title"), FontWeight = FontWeights.SemiBold, Foreground = Look.Brush(Look.Text) });
        box.Children.Add(new TextBlock { Text = Texts.Get("approval.detail"), TextWrapping = TextWrapping.Wrap, Foreground = Look.Brush(Look.Quiet), Margin = new(0, 4, 0, 12) });
        box.Children.Add(Strong(Texts.Get("approval.action"), "pureline.approve", () => Ask(new("trust"))));
        return new() { Child = box, Padding = new(16), CornerRadius = new(12), Margin = new(0, 20, 0, 0), Background = Look.Brush(Color.FromArgb(0x22, Look.Attention.R, Look.Attention.G, Look.Attention.B)) };
    }

    static Border Person(State state)
    {
        var level = new Border
        {
            CornerRadius = new(11), Padding = new(10, 3, 10, 4), VerticalAlignment = VerticalAlignment.Center,
            Background = Look.Brush(Color.FromArgb(0x26, Look.Accent.R, Look.Accent.G, Look.Accent.B)),
            Child = new TextBlock { Text = Sentence.Level(state.Level), Foreground = Look.Brush(Look.Accent), FontWeight = FontWeights.SemiBold },
        };
        var names = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
        names.Children.Add(new TextBlock { Text = state.Person, FontWeight = FontWeights.SemiBold, FontSize = 15, Foreground = Look.Brush(Look.Text), TextTrimming = TextTrimming.CharacterEllipsis });
        names.Children.Add(new TextBlock { Text = Texts.Get("person.level"), Foreground = Look.Brush(Look.Quiet) });
        var row = new DockPanel();
        DockPanel.SetDock(level, Dock.Right);
        row.Children.Add(level);
        row.Children.Add(names);
        return new() { Child = row, Padding = new(16, 12, 16, 12), CornerRadius = new(12), Margin = new(0, 20, 0, 0), Background = Look.Brush(Look.Panel) };
    }

    static TextBlock Line(string text, Color color, string id)
    {
        var line = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Foreground = Look.Brush(color), Margin = new(0, 16, 0, 0) };
        AutomationProperties.SetAutomationId(line, id);
        return line;
    }

    static StackPanel Row(params UIElement[] items)
    {
        var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new(0, 22, 0, 0) };
        foreach (var item in items) row.Children.Add(item);
        return row;
    }

    static Button Plain(string text, string id, Func<Task> action)
    {
        var button = new Button { Content = text, Padding = new(18, 8, 18, 9), HorizontalAlignment = HorizontalAlignment.Left };
        AutomationProperties.SetAutomationId(button, id);
        button.Click += async (_, _) => await action();
        return button;
    }

    static Button Strong(string text, string id, Func<Task> action)
    {
        var button = Plain(text, id, action);
        // The theme's own strong button, in our colour instead of the one chosen in Windows.
        button.SetResourceReference(StyleProperty, "AccentButtonStyle");
        var pressed = Color.FromArgb(0xE0, Look.Accent.R, Look.Accent.G, Look.Accent.B);
        foreach (var (name, color) in new[] { ("AccentButtonBackground", Look.Accent), ("AccentButtonBackgroundPointerOver", pressed), ("AccentButtonBackgroundPressed", pressed),
                                              ("AccentButtonForeground", Look.OnAccent), ("AccentButtonForegroundPointerOver", Look.OnAccent), ("AccentButtonForegroundPressed", Look.OnAccent) })
            button.Resources[name] = Look.Brush(color);
        return button;
    }

    static TextBlock Link(string text, string id, Func<Task> action)
    {
        var link = new Hyperlink(new Run(text)) { Foreground = Look.Brush(Look.Accent), TextDecorations = null };
        AutomationProperties.SetAutomationId(link, id);
        link.Click += async (_, _) => await action();
        return new(link) { VerticalAlignment = VerticalAlignment.Center };
    }
}
