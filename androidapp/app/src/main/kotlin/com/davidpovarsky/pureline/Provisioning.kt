package com.davidpovarsky.pureline

import android.app.Activity
import android.app.admin.DevicePolicyManager as Policy
import android.content.Context
import android.content.Intent
import android.database.ContentObserver
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings

/** Setup Wizard owns the screen. A work profile would leave the rest of the phone outside the VPN. */
class Provisioning : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        when (intent.action) {
            Policy.ACTION_GET_PROVISIONING_MODE -> {
                val allowed = if (Build.VERSION.SDK_INT >= 31)
                    intent.getIntegerArrayListExtra(Policy.EXTRA_PROVISIONING_ALLOWED_PROVISIONING_MODES) else null
                if (supportsPhone(Build.VERSION.SDK_INT, allowed)) {
                    setResult(RESULT_OK, Intent().putExtra(Policy.EXTRA_PROVISIONING_MODE, Policy.PROVISIONING_MODE_FULLY_MANAGED_DEVICE))
                }
            }
            Policy.ACTION_ADMIN_POLICY_COMPLIANCE -> {
                val managed = (application as App).managed
                managed.look()
                if (managed.owner.value) {
                    setResult(RESULT_OK)
                    openAfterSetup(applicationContext)
                }
            }
        }
        finish() // RESULT_CANCELED unless accepted above
    }
}

internal fun supportsPhone(api: Int, allowed: List<Int>?) =
    if (allowed == null) api < 31 else Policy.PROVISIONING_MODE_FULLY_MANAGED_DEVICE in allowed

// Integrated setup can finish without PROVISIONING_SUCCESSFUL. Let the wizard finish before showing Join.
private fun openAfterSetup(app: Context) {
    val settings = app.contentResolver
    val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
        override fun onChange(selfChange: Boolean) {
            if (Settings.Global.getInt(settings, Settings.Global.DEVICE_PROVISIONED, 0) == 0) return
            settings.unregisterContentObserver(this)
            app.startActivity(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
    settings.registerContentObserver(Settings.Global.getUriFor(Settings.Global.DEVICE_PROVISIONED), false, observer)
    observer.onChange(false)
}
