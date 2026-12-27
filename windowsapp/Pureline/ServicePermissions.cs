using System.IO;
using System.Security.AccessControl;
using System.Security.Principal;

namespace Pureline;

// ServiceBase freezes CanStop at startup. The service manager checks these rights on each new handle.
internal sealed class ServicePermissions(string name) : ObjectSecurity<int>(false, ResourceType.Service, name, AccessControlSections.Access)
{
    const int ChangeConfig = 2, Stop = 0x20, Delete = 0x10000;
    static readonly SecurityIdentifier Administrators = new(WellKnownSidType.BuiltinAdministratorsSid, null);
    static readonly SecurityIdentifier SystemAccount = new(WellKnownSidType.LocalSystemSid, null);
    // The SCM defaults for LocalSystem, Administrators, interactive users and service logons.
    internal const string DefaultAccess = "D:(A;;0x201fd;;;SY)(A;;0xf01ff;;;BA)(A;;0x2018d;;;IU)(A;;0x2018d;;;SU)";

    internal static void Restore(ObjectSecurity<int> permissions, Func<byte[]> read)
    {
        try
        {
            var bytes = read();
            var saved = new RawSecurityDescriptor(bytes, 0);
            if (saved.DiscretionaryAcl is not { Count: > 0 }) throw new InvalidDataException();
            permissions.SetSecurityDescriptorBinaryForm(bytes, AccessControlSections.Access);
        }
        catch (Exception error) when (error is ArgumentException or InvalidDataException or IOException or
            UnauthorizedAccessException or IndexOutOfRangeException or OverflowException or InvalidOperationException)
        {
            permissions.SetSecurityDescriptorSddlForm(DefaultAccess, AccessControlSections.Access);
        }
    }

    internal static void Restrict(ObjectSecurity<int> permissions)
    {
        // LocalSystem also belongs to Administrators. A deny rule would stop the signed updater too.
        const int rights = ChangeConfig | Stop | Delete;
        permissions.AddAccessRule(new(SystemAccount, rights, AccessControlType.Allow));
        permissions.RemoveAccessRule(new(Administrators, rights, AccessControlType.Allow));
    }

    internal static void Apply(bool locked)
    {
        foreach (var name in new[] { BackgroundService.Id, WireGuardTunnel.ServiceName })
        {
            var saved = Path.Combine(Store.Folder, name + ".acl");
            if (!locked && !File.Exists(saved)) continue;
            if (name == WireGuardTunnel.ServiceName && !WireGuardTunnel.Installed ||
                name == BackgroundService.Id && !Setup.Installed) continue;
            var permissions = new ServicePermissions(name);
            if (locked)
            {
                if (!File.Exists(saved)) Store.Write(saved, permissions.GetSecurityDescriptorBinaryForm());
                Restrict(permissions);
            }
            else Restore(permissions, () => File.ReadAllBytes(saved));
            permissions.Persist(name);
            Recovery(name, locked);
            if (!locked) File.Delete(saved);
        }
    }

    // Windows repeats the last action for every further crash.
    internal static void Recovery(string name, bool locked) =>
        Commands.Run("sc.exe", "failure", name, "reset=", "60", "actions=",
            locked ? "restart/2000" : "restart/2000/restart/5000/restart/30000");
}
