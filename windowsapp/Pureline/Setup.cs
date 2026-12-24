using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.ServiceProcess;
using Microsoft.Win32;

namespace Pureline;

/// <summary>Installs from the folder the app was opened in, and removes everything again. Runs elevated.</summary>
public static class Setup
{
    public static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Pureline");
    static readonly string Program = Path.Combine(Folder, "Pureline.exe");
    static readonly string Shortcut = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "Pureline.lnk");
    const string Entry = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Pureline";

    public static bool Installed => Array.Exists(ServiceController.GetServices(), s => s.ServiceName == BackgroundService.Id);

    /// <summary>Asks Windows for approval and waits. False when it was refused or failed.</summary>
    public static async Task<bool> Elevate(string argument)
    {
        try
        {
            using var process = Process.Start(new ProcessStartInfo(Environment.ProcessPath!, argument) { UseShellExecute = true, Verb = "runas" })!;
            await process.WaitForExitAsync();
            return process.ExitCode == 0;
        }
        catch (Win32Exception) { return false; }
    }

    public static void Install()
    {
        // The services run with full rights, so their files must be where only administrators can write.
        StopService();
        var source = AppContext.BaseDirectory;
        if (!Path.TrimEndingDirectorySeparator(source).Equals(Folder, StringComparison.OrdinalIgnoreCase))
        {
            var tunnel = new WireGuardTunnel();
            var wasOn = tunnel.State is TunnelState.Running or TunnelState.Starting;
            if (wasOn) tunnel.Stop();  // its files are in use
            foreach (var file in Directory.EnumerateFiles(source, "*", SearchOption.AllDirectories))
            {
                var target = Path.Combine(Folder, Path.GetRelativePath(source, file));
                Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                File.Copy(file, target, overwrite: true);
            }
            if (wasOn) tunnel.Start();
        }
        if (!Installed)
            Commands.Run("sc.exe", "create", BackgroundService.Id, "type=", "own", "start=", "auto", "DisplayName=", "Pureline", "binPath=", $"\"{Program}\" --service");
        Commands.Run("sc.exe", "failure", BackgroundService.Id, "reset=", "60", "actions=", "restart/2000/restart/5000/restart/30000");
        using (var key = Registry.LocalMachine.CreateSubKey(Entry))
        {
            key.SetValue("DisplayName", "Pureline");
            key.SetValue("DisplayIcon", Program);
            key.SetValue("DisplayVersion", typeof(Setup).Assembly.GetName().Version!.ToString(3));
            key.SetValue("UninstallString", $"\"{Program}\" --uninstall");
            key.SetValue("NoModify", 1);
            key.SetValue("NoRepair", 1);
        }
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell")!)!;
        var link = shell.CreateShortcut(Shortcut);
        link.TargetPath = Program;
        link.Save();
        Commands.Run("sc.exe", "start", BackgroundService.Id);
    }

    public static async Task Uninstall()
    {
        if (Installed)
        {
            await Pipe.Ask(new("leave"));  // also tells the account; without internet the PC is still cleaned below
            StopService();
            Commands.Run("sc.exe", "delete", BackgroundService.Id);
        }
        new WireGuardTunnel().Remove();
        if (new Vault().Load() is { } member) new Certificates().Remove(member.Certificate);
        if (Directory.Exists(Store.Folder)) Directory.Delete(Store.Folder, recursive: true);
        File.Delete(Shortcut);
        Registry.LocalMachine.DeleteSubKeyTree(Entry, throwOnMissingSubKey: false);
        foreach (var file in Directory.Exists(Folder) ? Directory.GetFiles(Folder, "*", SearchOption.AllDirectories) : [])
            try { File.Delete(file); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { DeleteLater(file); }
        if (Directory.Exists(Folder)) DeleteLater(Folder);
    }

    static void StopService()
    {
        if (!Installed) return;
        using var service = new ServiceController(BackgroundService.Id);
        if (service.Status != ServiceControllerStatus.Stopped)
        {
            service.Stop();
            service.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(30));
        }
    }

    [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    static extern bool MoveFileEx(string from, string? to, int flags);

    // This program cannot delete itself while it runs; Windows does it at the next start.
    static void DeleteLater(string path) => MoveFileEx(path, null, 4);
}
