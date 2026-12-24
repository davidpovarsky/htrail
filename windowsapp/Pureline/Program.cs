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
                return WireGuardTunnel.Run(file);
            case ["--service"]:
                ServiceBase.Run(new BackgroundService());
                return 0;
            case ["--install"]:
                return Try(() => { Setup.Install(); return Task.CompletedTask; });
            case ["--uninstall"]:
                // Windows' list of apps starts this without full rights.
                return Try(async () =>
                {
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

    static int Try(Func<Task> action)
    {
        try { action().GetAwaiter().GetResult(); return 0; }
        catch (Exception error) { Log.Write(error); return 1; }
    }
}
