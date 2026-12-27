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
    AppsWindow? apps;

    public event Action<Sentence>? StateShown;
    public event Action<string>? Updated;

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
        Loaded += (_, _) => Watch();
    }

    /// <summary>Also without the window, for the icon.</summary>
    public async void Watch()
    {
        if (timer.IsEnabled) return;
        timer.Start();
        await Ask(new("state"));
    }

    async Task Ask(Request request)
    {
        if (asking) return;
        asking = true;
        if (request.Action != "state") { (note, question) = (null, null); Render(shown.State, shown.Installed, busy: true); }
        var state = await Pipe.Ask(request);
        asking = false;
        if (request.Action != "state") shown.Note = "changed";
        if (state is { Version.Length: > 0 } && state.Version != Update.Current.ToString(3) && Setup.InstalledProgram is { } program && program != Environment.ProcessPath)
        {
            timer.Stop();
            Updated?.Invoke(program);
            return;
        }
        Render(state, state != null || Setup.Installed);
    }

    internal void Show(string about) => question = about;  // for the preview pictures

    /// <summary>Draws again only when something changed, so typing and focus are not lost.</summary>
    public void Render(State? state, bool installed, bool busy = false)
    {
        var next = (state, installed, note ?? state?.Error, busy || state is { Busy: true }, Look.Dark);
        if (next == shown) return;
        shown = next;
        if (state is not { Joined: true } || !ChoosesApps(state)) apps?.Close();
        page.Children.Clear();
        page.IsEnabled = !next.Item4;
        if (state == null) Install(installed);
        else if (!state.Joined) Join();
        else if (question is "lock" or "unlock") Code(question);
        else if (question != null) Confirm(state);
        else Connected(state);
        if (next.Item3 is { } problem) page.Children.Add(Line(Texts.Get(problem), Look.Attention, "pureline.error"));
        StateShown?.Invoke(state is { Joined: true } ? Sentence.For(state) : new(state == null ? (installed ? "service" : "setup") : "join", Mark.Plus));
    }

    /// <summary>An older server has no list. At the other levels nothing or everything passes, and a locked PC is not changed.</summary>
    static bool ChoosesApps(State state) => state is { OffersApps: true, Removed: false, Locked: false } && state.Level is not ("none" or "blocked");

    Button AppsRow()
    {
        var arrow = new TextBlock { Text = "\uE76C", FontFamily = new("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = 12, VerticalAlignment = VerticalAlignment.Center,
            Foreground = Look.Brush(Look.Quiet), RenderTransformOrigin = new(0.5, 0.5), RenderTransform = new ScaleTransform(Texts.Hebrew ? -1 : 1, 1) };
        var row = new DockPanel();
        DockPanel.SetDock(arrow, Dock.Right);
        row.Children.Add(arrow);
        row.Children.Add(new TextBlock { Text = Texts.Get("apps.title"), FontSize = 15 });
        var button = new Button { Content = row, Padding = new(16, 12, 16, 12), Margin = new(0, 8, 0, 0), HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch };
        AutomationProperties.SetAutomationId(button, "pureline.apps");
        AutomationProperties.SetName(button, Texts.Get("apps.title"));
        button.Click += (_, _) =>
        {
            if (apps == null)
            {
                apps = new AppsWindow { Owner = this };
                apps.Closed += (_, _) => apps = null;
                apps.Show();
                _ = apps.Load();
            }
            else apps.Activate();
        };
        return button;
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
        if (ChoosesApps(state)) page.Children.Add(AppsRow());
        var row = new DockPanel { Margin = new(0, 22, 0, 0), LastChildFill = false };
        if (state.Locked)
        {
            var open = Plain(Texts.Get("unlock.action"), "pureline.unlock", () => Question("unlock"));
            DockPanel.SetDock(open, Dock.Left);
            row.Children.Add(open);
            page.Children.Add(Line(Texts.Get("lock.on"), Look.Quiet, "pureline.locked"));
            page.Children.Add(row);
            return;
        }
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
        if (state.Trusted && !state.Removed && state.Phase is (Phase.On or Phase.Checking or Phase.Unconfirmed))
        {
            var close = Link(Texts.Get("lock.action"), "pureline.lock", () => Question("lock"));
            close.Margin = new(0, 0, 18, 0);
            DockPanel.SetDock(close, Dock.Right);
            row.Children.Add(close);
        }
        page.Children.Add(row);
    }

    Task Question(string about) { question = about; Again(); return Task.CompletedTask; }

    /// <summary>Setting the lock asks for the code twice, because nobody can read it back.</summary>
    void Code(string about)
    {
        Heading(new(about, Mark.Attention), Texts.Get(about + ".question"), Texts.Get(about + ".message"));
        PasswordBox Field(string name, string id)
        {
            var field = new PasswordBox { FontSize = 18, MaxLength = 64, Margin = new(0, 6, 0, 0), Padding = new(10, 8, 10, 8), FlowDirection = FlowDirection.LeftToRight };
            AutomationProperties.SetAutomationId(field, id);
            AutomationProperties.SetName(field, Texts.Get(name));
            page.Children.Add(new TextBlock { Text = Texts.Get(name), Foreground = Look.Brush(Look.Quiet), Margin = new(0, 16, 0, 0) });
            page.Children.Add(field);
            return field;
        }
        var code = Field(about == "lock" ? "lock.code" : "unlock.code", "pureline.lockcode");
        var again = about == "lock" ? Field("lock.again", "pureline.lockagain") : null;
        var go = Strong(Texts.Get(about + ".action"), "pureline.confirm", () => Ask(new(about, code.Password)));
        (go.IsDefault, go.IsEnabled) = (true, false);
        void Check() => go.IsEnabled = code.Password.Length >= CodeLock.Shortest && (again == null || again.Password == code.Password);
        code.PasswordChanged += (_, _) => Check();
        if (again != null) again.PasswordChanged += (_, _) => Check();
        var stay = Plain(Texts.Get("cancel.action"), "pureline.cancel", () => { question = null; Again(); return Task.CompletedTask; });
        stay.IsCancel = true;
        stay.Margin = new(10, 0, 0, 0);
        page.Children.Add(Row(go, stay));
        if (live) Dispatcher.BeginInvoke(() => Keyboard.Focus(code), DispatcherPriority.Input);
    }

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
        // Empty when the title already says everything.
        if ((detail ?? sentence.Detail) is not { Length: > 0 } more) return;
        var small = Line(more, Look.Quiet, "pureline.detail");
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
