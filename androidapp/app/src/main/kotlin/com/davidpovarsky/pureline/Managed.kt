package com.davidpovarsky.pureline

import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.os.UserManager
import kotlinx.coroutines.flow.MutableStateFlow

/** Only names this app to Android as one that may manage a phone. */
class Administrator : DeviceAdminReceiver()

/**
 * A phone that was set up from the start as managed by Pureline (Android's "device owner"). Only there can a lock really hold: on any
 * other phone the VPN can be stopped and the app removed in Settings. Does nothing when this app does not manage the phone.
 */
class Managed(private val context: Context) {
    private val policies = context.getSystemService(DevicePolicyManager::class.java)
    private val me = ComponentName(context, Administrator::class.java)
    private var releaseVpn = false

    /** Android does not tell an app that is already running that it now manages the phone, so somebody has to look. */
    val owner = MutableStateFlow(false)
    fun look() { owner.value = policies.isDeviceOwnerApp(context.packageName) }
    init { look() }

    fun hasLockRules() = owner.value && policies.getUserRestrictions(me).getBoolean(UserManager.DISALLOW_CONFIG_VPN)

    fun follow(state: State, certificate: String?): Boolean {
        if (!owner.value || state.unreadable) return true
        val locked = state.locked
        val name = context.packageName
        val steps = mutableListOf<() -> Unit>()
        if (locked) {
            steps += { policies.setUninstallBlocked(me, name, true) }
            releaseVpn = true
            steps += {
                // A removed app on the exception list would make Android reject the entire VPN policy.
                val present = state.open.filterTo(mutableSetOf()) {
                    runCatching { context.packageManager.getPackageInfo(it, 0) }.isSuccess
                }
                policies.setAlwaysOnVpnPackage(me, name, true, present)
            }
        } else {
            steps += {
                // Taking the choice of VPN back closes the tunnel, and from Android 12 also its approval, so filtering would end by
                // unlocking alone. While the phone is in the account only the block around the tunnel is lifted.
                val gone = !state.joined || state.removed
                val ours = policies.getAlwaysOnVpnPackage(me) == name
                // Before Android 12, clearing this unconditionally would also cancel a family's own always-on choice.
                if (Build.VERSION.SDK_INT >= 31 || releaseVpn || hasLockRules() || policies.isUninstallBlocked(me, name) || gone && ours) {
                    releaseVpn = true
                    policies.setAlwaysOnVpnPackage(me, if (ours && !gone) name else null, false)
                    releaseVpn = false
                }
            }
        }
        // Android 12+ clears a user VPN on restriction. Let Android take ownership first.
        for (rule in phoneRules(Build.VERSION.SDK_INT)) steps += {
            if (locked) policies.addUserRestriction(me, rule) else policies.clearUserRestriction(me, rule)
        }
        if (!locked) steps += { policies.setUninstallBlocked(me, name, false) }
        if (Build.VERSION.SDK_INT >= 30) steps += {
            policies.setUserControlDisabledPackages(me, if (locked) listOf(name) else emptyList())
        }
        if (!state.removed && certificate != null) steps += {
            if (!AndroidCertificates.trusted(certificate)) check(policies.installCaCert(me, certificate.toByteArray()))
        }
        return applyPolicies(steps)
    }
}

@Suppress("DEPRECATION") // Android 11 removed work profiles on fully managed phones.
internal fun phoneRules(api: Int) = buildList {
    add(UserManager.DISALLOW_CONFIG_VPN)
    add(UserManager.DISALLOW_SAFE_BOOT)
    add(UserManager.DISALLOW_CONFIG_CREDENTIALS)
    add(UserManager.DISALLOW_ADD_USER)
    add(UserManager.DISALLOW_USER_SWITCH)
    if (api == 29) add(UserManager.DISALLOW_ADD_MANAGED_PROFILE)
    add(UserManager.DISALLOW_DEBUGGING_FEATURES)
    add(UserManager.DISALLOW_FACTORY_RESET)
}

// One failed operation must never prevent the remaining restrictions from being lifted.
internal fun applyPolicies(steps: List<() -> Unit>): Boolean {
    var complete = true
    for (step in steps) try { step() } catch (error: Exception) { Log.write(error); complete = false }
    return complete
}
