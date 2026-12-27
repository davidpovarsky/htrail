package com.davidpovarsky.pureline

import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val app get() = application as App
    private var afterApproval: (suspend () -> Unit)? = null
    private val vpnApproval = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        val next = afterApproval
        afterApproval = null
        app.scope.launch { if (it.resultCode == RESULT_OK) next?.invoke() else app.device.refused() }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val device = app.device
        setContent {
            val state by device.state.collectAsState()
            val managed by app.managed.owner.collectAsState()
            Home(state.copy(managed = managed), Actions(
                // Android's question comes first, because a code can be used only once.
                join = { code -> withVpn { device.join(code, Build.MODEL) } },
                approve = ::approve,
                turnOn = { withVpn { device.turnOn() } },
                turnOff = { app.scope.launch { device.turnOff() } },
                leave = { app.scope.launch { device.leave() } },
                vpnSettings = { open(Settings.ACTION_VPN_SETTINGS) },
                certificateSettings = { open(Settings.ACTION_SECURITY_SETTINGS) },
                apps = if (resources.getBoolean(R.bool.screen_check)) Apps(this)::all else null,
                choose = { app.scope.launch { device.choose(it) } },
                unfiltered = device::unfiltered,
                decide = device::decide,
                installed = { names -> names.filterTo(mutableSetOf()) { runCatching { packageManager.getPackageInfo(it, 0) }.isSuccess } },
                screenSettings = { open(Settings.ACTION_ACCESSIBILITY_SETTINGS) },
                lock = { app.scope.launch { device.lock(it) } },
                unlock = { app.scope.launch { device.unlock(it) } },
            ))
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) { while (true) { device.refresh(); delay(5_000) } }
        }
    }

    override fun onStart() { super.onStart(); app.managed.look() }

    private fun withVpn(action: suspend () -> Unit) {
        val question = VpnService.prepare(this)
        if (question == null) app.scope.launch { action() } else { afterApproval = action; vpnApproval.launch(question) }
    }

    private fun approve() {
        app.scope.launch {
            app.device.saveCertificate { AndroidCertificates.saveToDownloads(this@MainActivity, it) }
            if (app.device.state.value.problem == null) runOnUiThread { open(Settings.ACTION_SECURITY_SETTINGS) }
        }
    }

    private fun open(screen: String) {
        // Some makers leave a screen out, and the main one always exists.
        try { startActivity(Intent(screen)) } catch (_: android.content.ActivityNotFoundException) { startActivity(Intent(Settings.ACTION_SETTINGS)) }
    }
}
