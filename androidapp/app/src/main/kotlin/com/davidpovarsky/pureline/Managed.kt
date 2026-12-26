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

    /** Android does not tell an app that is already running that it now manages the phone, so somebody has to look. */
    val owner = MutableStateFlow(false)
    fun look() { owner.value = policies.isDeviceOwnerApp(context.packageName) }
    init { look() }

    fun follow(locked: Boolean, around: Set<String>, certificate: String?) {
        if (!owner.value) return
        try {
            // Here the person does not have to approve it in Settings.
            if (certificate != null && !AndroidCertificates.trusted(certificate)) policies.installCaCert(me, certificate.toByteArray())
            if (locked) {
                // Nothing leaves the phone beside the tunnel, except the apps under the screen check.
                policies.setAlwaysOnVpnPackage(me, context.packageName, true, around)
                RULES.forEach { policies.addUserRestriction(me, it) }
            } else {
                RULES.forEach { policies.clearUserRestriction(me, it) }
                policies.setAlwaysOnVpnPackage(me, null, false)
            }
            policies.setUninstallBlocked(me, context.packageName, locked)
            if (Build.VERSION.SDK_INT >= 30) policies.setUserControlDisabledPackages(me, if (locked) listOf(context.packageName) else emptyList())
        } catch (error: Exception) {
            Log.write(error)
        }
    }

    private companion object {
        val RULES = listOf(UserManager.DISALLOW_CONFIG_VPN, UserManager.DISALLOW_SAFE_BOOT, UserManager.DISALLOW_CONFIG_CREDENTIALS, UserManager.DISALLOW_ADD_USER)
    }
}
