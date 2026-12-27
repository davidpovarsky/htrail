using System.ServiceProcess;

namespace Pureline;

public static class Program
{
    [STAThread]
    public static int Main(string[] arguments)
    {
        switch (arguments)
        {
            case ["/service", var file]:
                _ = Task.Run(Outside.Watch);
                return WireGuardTunnel.Run(file);
            case ["--service"]:
                ServiceBase.Run(new BackgroundService());
                return 0;
            case ["--install"]:
                return Try(() => { Setup.Install(); return Task.CompletedTask; }, installing: true);
            case ["--uninstall", .. var how]:
                // Windows' list of apps starts this without full rights.
                return Try(async () =>
                {
                    if (Setup.Held && !Setup.FailedStart())
                    {
                        if (how is not ["--quiet"]) System.Windows.MessageBox.Show(Texts.Get("lock.uninstall"), "Pureline", System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Information,
                            System.Windows.MessageBoxResult.OK, Texts.Hebrew ? System.Windows.MessageBoxOptions.RtlReading | System.Windows.MessageBoxOptions.RightAlign : 0);
                        throw new InvalidOperationException("locked");
                    }
                    if (Environment.IsPrivilegedProcess) await Setup.Uninstall();
                    else if (!await Setup.Elevate("--uninstall")) throw new InvalidOperationException("not removed");
                });
#if DEBUG
            // For tests without a person at the keyboard: prints what the service answers.
            case ["--ask", var action, .. var rest]:
                var state = Pipe.Ask(new(action, rest.FirstOrDefault())).GetAwaiter().GetResult();
                System.IO.File.WriteAllText("pureline-state.json", System.Text.Json.JsonSerializer.Serialize(state) + "\n" + (state == null ? "" : Sentence.For(state).Key));
                return state == null ? 1 : 0;
#endif
            default:
                return App.Open(arguments);
        }
    }

    static int Try(Func<Task> action, bool installing = false)
    {
        try { action().GetAwaiter().GetResult(); return 0; }
        catch (Exception error)
        {
            Log.Write(error);
#if DEBUG
            if (installing && Environment.IsPrivilegedProcess)
                try
                {
                    var reason = error is System.IO.InvalidDataException ? error.Message : error.GetType().Name;
                    System.IO.File.WriteAllText(System.IO.Path.Combine(Store.Folder, "installer-error"), $"{reason} {error.HResult:x8}\n{error.StackTrace}");
                }
                catch (Exception) { }
#endif
            return 1;
        }
    }
}
