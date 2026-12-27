using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Security.Principal;
using System.ServiceProcess;
using Microsoft.Win32;

namespace Pureline;

/// <summary>Installs from the folder the app was opened in, and removes everything again. Runs elevated.</summary>
public static class Setup
{
    public static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Pureline");
    static readonly string Shortcut = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "Pureline.lnk");
    const string AtSignIn = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Run";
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

    /// <summary>
    /// Every version has a folder of its own. The tunnel keeps running from the old one until it next starts,
    /// so an update never leaves a moment without filtering, and going back is only a matter of the path.
    /// </summary>
    public static void Install()
    {
        using var identity = WindowsIdentity.GetCurrent();
        if (Held && !identity.IsSystem && !FailedStart())
        {
            AskForUpdate();
            return;
        }
        Store.Prepare();
        using var installing = InstallGuard();
        // The services run with full rights, so their files must be where only administrators can write.
        var target = Path.Combine(Folder, Update.Current.ToString(3));
        var (program, before) = (Path.Combine(target, "Pureline.exe"), ServiceProgram(BackgroundService.Id));
        if (!Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory).Equals(target, StringComparison.OrdinalIgnoreCase) && !InUse(target))
        {
            if (Directory.Exists(target)) Directory.Delete(target, true);
            foreach (var file in Directory.EnumerateFiles(AppContext.BaseDirectory, "*", SearchOption.AllDirectories))
            {
                var copy = Path.Combine(target, Path.GetRelativePath(AppContext.BaseDirectory, file));
                Directory.CreateDirectory(Path.GetDirectoryName(copy)!);
                File.Copy(file, copy);
            }
        }
        try { Use(program); }
        catch when (before != null && before != program && File.Exists(before))
        {
            Use(before);
            throw;
        }
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell")!)!;
        var link = shell.CreateShortcut(Shortcut);
        link.TargetPath = program;
        link.Save();
        using (var key = Registry.LocalMachine.CreateSubKey(Entry))
        {
            key.SetValue("DisplayName", "Pureline");
            key.SetValue("DisplayIcon", program);
            key.SetValue("DisplayVersion", Update.Current.ToString(3));
            key.SetValue("UninstallString", $"\"{program}\" --uninstall");
            key.SetValue("NoModify", 1);
            key.SetValue("NoRepair", 1);
        }
        // The icon near the clock, for everyone who signs in.
        using (var key = Registry.LocalMachine.CreateSubKey(AtSignIn)) key.SetValue("Pureline", $"\"{program}\" --quiet");
    }

    static void Use(string program)
    {
        StopService();
        var command = $"\"{program}\" --service";
        if (Installed) Commands.Run("sc.exe", "config", BackgroundService.Id, "binPath=", command);
        else Commands.Run("sc.exe", "create", BackgroundService.Id, "type=", "own", "start=", "auto", "DisplayName=", "Pureline", "binPath=", command);
        ServicePermissions.Recovery(BackgroundService.Id, Held);
        if (WireGuardTunnel.Installed) Commands.Run("sc.exe", "config", WireGuardTunnel.ServiceName, "binPath=", WireGuardTunnel.Command(program));
        Commands.Run("sc.exe", "start", BackgroundService.Id);
        // Started is not enough: it has to answer.
        for (var i = 0; Pipe.Ask(new("state")).GetAwaiter().GetResult() == null; i++)
        {
            if (i == 10) throw new InvalidOperationException("the service does not answer");
            Thread.Sleep(1000);
        }
    }

    static FileStream InstallGuard() => File.Open(Path.Combine(Store.Folder, "installing"), FileMode.OpenOrCreate, FileAccess.Write, FileShare.None);

    static void AskForUpdate()
    {
        var version = Update.Current.ToString(3);
        var source = Directory.GetParent(Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory))!.FullName;
        var ticket = Guid.NewGuid().ToString("N");
        var inbox = Directory.CreateDirectory(Path.Combine(Update.Inbox, ticket)).FullName;
        try
        {
            foreach (var file in new[] { "latest.json", "package.zip" })
                File.Copy(Path.Combine(source, file), Path.Combine(inbox, file));
            var reply = Pipe.Ask<string>(new("install", version, ticket)).GetAwaiter().GetResult();
            if (reply != "accepted") throw new InvalidDataException(reply ?? "no installer reply");
        }
        finally { Directory.Delete(inbox, true); }
        for (var i = 0; i < 120; i++)
        {
            using var key = Registry.LocalMachine.OpenSubKey(Entry);
            if (key?.GetValue("DisplayVersion") as string == version) return;
            Thread.Sleep(500);
        }
        throw new InvalidOperationException("update did not finish");
    }

    /// <summary>The program Windows starts for a service, or null.</summary>
    static string? ServiceProgram(string service)
    {
        using var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\" + service);
        return (key?.GetValue("ImagePath") as string)?.Split('"') is [_, var program, ..] ? program : null;
    }

    static bool InUse(string folder) => Array.Exists(Process.GetProcessesByName("Pureline"), p =>
    {
        using (p)
            try { return p.MainModule!.FileName.StartsWith(folder + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase); }
            catch (Exception error) when (error is Win32Exception or InvalidOperationException) { return true; }  // unknown: leave it alone
    });

    /// <summary>Only from the installed service. A folder something still runs from waits for the next start.</summary>
    public static void RemoveOldVersions()
    {
        var own = Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory);
        if (!string.Equals(Path.GetDirectoryName(own), Folder, StringComparison.OrdinalIgnoreCase)) return;
        // An update is still checking this service, and may go back to the version before it.
        Thread.Sleep(TimeSpan.FromMinutes(2));
        using var installing = InstallGuard();
        using var entry = Registry.LocalMachine.OpenSubKey(Entry);
        using var run = Registry.LocalMachine.OpenSubKey(AtSignIn);
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell")!)!;
        string? shortcut = File.Exists(Shortcut) ? shell.CreateShortcut(Shortcut).TargetPath : null;
        string?[] programs = [ServiceProgram(WireGuardTunnel.ServiceName), shortcut, entry?.GetValue("DisplayIcon") as string,
            entry?.GetValue("UninstallString") as string, run?.GetValue("Pureline") as string];
        foreach (var folder in Directory.GetDirectories(Folder))
            try
            {
                if (folder.Equals(own, StringComparison.OrdinalIgnoreCase) || Referenced(folder, programs) || InUse(folder)) continue;
                Directory.Delete(folder, true);
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException) { Log.Write(error); }
    }

    internal static bool Referenced(string folder, params string?[] programs) =>
        programs.Any(p => p?.TrimStart('"').StartsWith(folder + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) == true);

    /// <summary>The program of the installed version; another one than ours after an update.</summary>
    public static string? InstalledProgram => ServiceProgram(BackgroundService.Id) is { } program && File.Exists(program) ? program : null;

    /// <summary>Locked, also when the service was stopped to get around it. Only an administrator can read the file.</summary>
    public static bool Held => Environment.IsPrivilegedProcess && new Vault().LoadLock() != null;

    // A silent pipe, a crash awaiting recovery, or the stop between versions is not a failed start.
    internal static bool FailedStart()
    {
        using var installing = InstallGuard();
        if (Installed)
        {
            using var service = new ServiceController(BackgroundService.Id);
            if (!CannotStart(() => { service.Refresh(); return service.Status; }, () =>
            {
                service.Start();
                service.WaitForStatus(ServiceControllerStatus.Running, TimeSpan.FromSeconds(15));
            })) return false;
        }
        ServicePermissions.Apply(false);
        return true;
    }

    internal static bool CannotStart(Func<ServiceControllerStatus> status, Action start)
    {
        if (status() != ServiceControllerStatus.Stopped) return false;
        try { start(); return false; }
        catch (Exception error) when (error is InvalidOperationException or System.ServiceProcess.TimeoutException)
        {
            return status() == ServiceControllerStatus.Stopped;
        }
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
        using (var key = Registry.LocalMachine.CreateSubKey(AtSignIn)) key.DeleteValue("Pureline", throwOnMissingValue: false);
        foreach (var file in Directory.Exists(Folder) ? Directory.GetFiles(Folder, "*", SearchOption.AllDirectories) : [])
            try { File.Delete(file); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { DeleteLater(file); }
        if (!Directory.Exists(Folder)) return;
        foreach (var folder in Directory.GetDirectories(Folder, "*", SearchOption.AllDirectories).OrderByDescending(f => f.Length).Append(Folder))
            try { Directory.Delete(folder); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { DeleteLater(folder); }
    }

    static void StopService()
    {
        if (!Installed) return;
        using var service = new ServiceController(BackgroundService.Id);
        if (service.Status != ServiceControllerStatus.Stopped)
        {
            if (service.Status != ServiceControllerStatus.StopPending) service.Stop();
            service.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(30));
        }
    }

    [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    static extern bool MoveFileEx(string from, string? to, int flags);

    // This program cannot delete itself while it runs; Windows does it at the next start.
    static void DeleteLater(string path) => MoveFileEx(path, null, 4);
}
