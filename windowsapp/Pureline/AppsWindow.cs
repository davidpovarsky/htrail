using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace Pureline;

/// <summary>The apps that cannot be filtered, and what to do with each. The same screen exists on the other systems (docs/PLATFORM_APPS.md).</summary>
public sealed class AppsWindow : Window
{
    // The colour of an app's letter follows from its id, the same on every system.
    static readonly int[] Colours = [0xC13584, 0x1668D6, 0x1A7F45, 0x0F7F66, 0x4B6FD6, 0xB4232A, 0x8A5A00, 0x6B4FB3];

    readonly Func<Request, Task<AppsAnswer?>> ask;
    readonly StackPanel groups = new();
    readonly TextBox search = new() { Margin = new(0, 14, 0, 0), Padding = new(10, 7, 10, 7) };
    readonly TextBlock note = Small("pureline.apps.note"), problem = Small("pureline.apps.problem"), nothing = Small("pureline.apps.nothing");
    readonly ProgressBar wait = new() { IsIndeterminate = true, Margin = new(0, 20, 0, 0) };
    readonly Button retry = new() { Margin = new(0, 14, 0, 0), Padding = new(18, 8, 18, 9), Visibility = Visibility.Collapsed };
    List<(FrameworkElement Group, FrameworkElement Row, string Words)> rows = [];

    public AppsWindow(Func<Request, Task<AppsAnswer?>>? ask = null)
    {
        this.ask = ask ?? (request => Pipe.Ask<AppsAnswer>(request));
        (Title, Width, Height, MinWidth, MinHeight) = (Texts.Get("apps.title"), 520, 720, 400, 360);
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        ShowInTaskbar = false;
        FlowDirection = Texts.Hebrew ? FlowDirection.RightToLeft : FlowDirection.LeftToRight;
        (FontFamily, FontSize) = (new("Segoe UI Variable Text, Segoe UI"), 14);
        var title = new TextBlock { Text = Title, FontSize = 26, FontWeight = FontWeights.SemiBold, FontFamily = new("Segoe UI Variable Display, Segoe UI"), TextWrapping = TextWrapping.Wrap, Foreground = Look.Brush(Look.Text) };
        AutomationProperties.SetHeadingLevel(title, AutomationHeadingLevel.Level1);
        AutomationProperties.SetName(search, Texts.Get("apps.search"));
        AutomationProperties.SetAutomationId(search, "pureline.apps.search");
        AutomationProperties.SetLiveSetting(problem, AutomationLiveSetting.Assertive);
        problem.Foreground = Look.Brush(Look.Attention);
        nothing.Text = Texts.Get("apps.nothing");
        nothing.Visibility = Visibility.Collapsed;
        retry.Content = Texts.Get("retry.action");
        retry.Click += async (_, _) => await Load();
        var hint = new TextBlock { Text = Texts.Get("apps.search"), Foreground = Look.Brush(Look.Quiet), IsHitTestVisible = false, VerticalAlignment = VerticalAlignment.Center, Margin = new(14, 14, 14, 0) };
        search.TextChanged += (_, _) => { hint.Visibility = search.Text == "" ? Visibility.Visible : Visibility.Collapsed; Filter(); };
        var field = new Grid();
        field.Children.Add(search);
        field.Children.Add(hint);
        var page = new StackPanel { Margin = new(28, 20, 28, 28) };
        foreach (var part in new UIElement[] { title, note, field, problem, retry, wait, groups, nothing }) page.Children.Add(part);
        Content = new ScrollViewer { Content = page, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
    }

    public async Task Load()
    {
        (wait.Visibility, retry.Visibility, problem.Text) = (Visibility.Visible, Visibility.Collapsed, "");
        Draw(await ask(new("apps")) ?? new(null, "apps.failed"));
    }

    async Task Choose(UnfilteredApp app, string choice)
    {
        if (choice == app.Choice) return;
        problem.Text = "";
        groups.IsEnabled = false;
        Draw(await ask(new("choose", choice, app.Id)) ?? new(null, "apps.notSaved"));
        groups.IsEnabled = true;
    }

    internal void Draw(AppsAnswer answer)
    {
        wait.Visibility = Visibility.Collapsed;
        problem.Text = answer.Problem == null ? "" : Texts.Get(answer.Problem);
        problem.Visibility = answer.Problem == null ? Visibility.Collapsed : Visibility.Visible;
        if (answer.List is not { } list)
        {
            if (rows.Count == 0) retry.Visibility = Visibility.Visible;
            return;
        }
        groups.Children.Clear();
        rows = [];
        var open = list.Apps.Where(a => a.Choice == null).ToArray();
        note.Text = Texts.Get("apps.note") + (open.Length == 0 ? "" : " " + Texts.Get(list.Undecided == "block" ? "apps.untilBlocked" : "apps.untilToday"));
        foreach (var (name, apps) in new[] { ("apps.toChoose", open), ("apps.chosen", list.Apps.Where(a => a.Choice != null).ToArray()) })
        {
            if (apps.Length == 0) continue;
            var (group, box) = (new StackPanel { Margin = new(0, 20, 0, 0) }, new StackPanel());
            var heading = new TextBlock { Text = Texts.Get(name), FontWeight = FontWeights.SemiBold, Foreground = Look.Brush(Look.Quiet), Margin = new(4, 0, 4, 8) };
            AutomationProperties.SetHeadingLevel(heading, AutomationHeadingLevel.Level2);
            group.Children.Add(heading);
            group.Children.Add(new Border { Child = box, CornerRadius = new(8), Background = Look.Brush(Look.Panel) });
            foreach (var app in apps)
            {
                var row = Row(app);
                box.Children.Add(row);
                rows.Add((group, row, string.Join(' ', app.Names.Values.Append(app.Id)).ToLowerInvariant()));
            }
            groups.Children.Add(group);
        }
        Filter();
    }

    static string NameOf(UnfilteredApp app) => app.Names.GetValueOrDefault(Texts.Hebrew ? "he" : "en") ?? app.Id;

    DockPanel Row(UnfilteredApp app)
    {
        var (name, row) = (NameOf(app), new DockPanel { Margin = new(14, 7, 14, 7), MinHeight = 38 });
        var colour = Colours[System.Text.Encoding.UTF8.GetBytes(app.Id).Sum(b => b) % Colours.Length];
        var letter = new Border
        {
            Width = 32, Height = 32, CornerRadius = new(6), Margin = new(0, 0, 12, 0), VerticalAlignment = VerticalAlignment.Center, Background = Look.Brush(Rgb(colour)),
            Child = new TextBlock { Text = name[..1].ToUpperInvariant(), Foreground = Brushes.White, FontWeight = FontWeights.Bold, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center },
        };
        DockPanel.SetDock(letter, Dock.Left);
        row.Children.Add(letter);
        var state = StateTag(app.Choice);
        FrameworkElement end = app.Managed ? state : Menu(app, name, state);
        end.VerticalAlignment = VerticalAlignment.Center;
        DockPanel.SetDock(end, Dock.Right);
        row.Children.Add(end);
        var words = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
        words.Children.Add(new TextBlock { Text = name, FontSize = 15, Foreground = Look.Brush(Look.Text), TextTrimming = TextTrimming.CharacterEllipsis });
        if (app.Managed) words.Children.Add(new TextBlock { Text = Texts.Get("apps.managed"), FontSize = 12, Foreground = Look.Brush(Look.Quiet), TextWrapping = TextWrapping.Wrap });
        row.Children.Add(words);
        return row;
    }

    Button Menu(UnfilteredApp app, string name, Border state)
    {
        var inside = new StackPanel { Orientation = Orientation.Horizontal };
        inside.Children.Add(state);
        inside.Children.Add(new TextBlock { Text = "\uE70D", FontFamily = new("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = 10, Margin = new(8, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, Foreground = Look.Brush(Look.Quiet) });
        var button = new Button { Content = inside, Padding = new(8, 4, 8, 4) };
        AutomationProperties.SetName(button, $"{name}, {((TextBlock)state.Child).Text}");
        AutomationProperties.SetAutomationId(button, "pureline.app." + app.Id);
        // A menu opens in a window of its own, which does not take the direction from this one.
        var menu = new ContextMenu { PlacementTarget = button, Placement = PlacementMode.Bottom, FlowDirection = FlowDirection };
        foreach (var choice in new[] { "block", "open" })
        {
            var item = new MenuItem { Header = Texts.Get("apps." + choice), IsChecked = app.Choice == choice };
            item.Click += async (_, _) => await Choose(app, choice);
            menu.Items.Add(item);
        }
        button.ContextMenu = menu;
        button.Click += (_, _) => menu.IsOpen = true;
        return button;
    }

    static Border StateTag(string? choice)
    {
        var (key, back, text) = (choice, Look.Dark) switch
        {
            ("open", false) => ("level.none", 0xE1E4E6, 0x454B50), ("open", true) => ("level.none", 0x3A3D40, 0xD3D7DA),
            ("block", false) => ("level.blocked", 0xF9D3CF, 0x8E1F17), ("block", true) => ("level.blocked", 0x54211D, 0xFFB0A8),
            (_, false) => ("apps.undecided", 0xFBE3C4, 0x7A4300), _ => ("apps.undecided", 0x4F3511, 0xFFCE8F),
        };
        return new() { CornerRadius = new(11), Padding = new(10, 3, 10, 4), Background = Look.Brush(Rgb(back)),
            Child = new TextBlock { Text = Texts.Get(key), FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = Look.Brush(Rgb(text)) } };
    }

    void Filter()
    {
        var wanted = search.Text.Trim().ToLowerInvariant();
        foreach (var (_, row, words) in rows) row.Visibility = words.Contains(wanted) ? Visibility.Visible : Visibility.Collapsed;
        foreach (var group in rows.GroupBy(r => r.Group))
            group.Key.Visibility = group.Any(r => r.Row.Visibility == Visibility.Visible) ? Visibility.Visible : Visibility.Collapsed;
        nothing.Visibility = rows.Count > 0 && rows.All(r => r.Row.Visibility != Visibility.Visible) ? Visibility.Visible : Visibility.Collapsed;
    }

    static Color Rgb(int value) => Color.FromRgb((byte)(value >> 16), (byte)(value >> 8), (byte)value);

    static TextBlock Small(string id)
    {
        var text = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = Look.Brush(Look.Quiet), Margin = new(0, 8, 0, 0) };
        AutomationProperties.SetAutomationId(text, id);
        return text;
    }
}
