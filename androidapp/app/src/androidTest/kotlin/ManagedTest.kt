package com.davidpovarsky.pureline

import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Intent
import android.graphics.Bitmap
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import androidx.test.platform.app.InstrumentationRegistry
import java.net.URL
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assume.assumeTrue
import org.junit.Test

/** The debugging restriction can stop adb. Run the rest on the emulator and return the picture over its host network. */
class ManagedTest {
    @Test fun managed() = runBlocking {
        assumeTrue(InstrumentationRegistry.getArguments().getString("managed") == "yes")
        check(Build.VERSION.SDK_INT >= 30)
        val runner = InstrumentationRegistry.getInstrumentation()
        val app = runner.targetContext.applicationContext as App
        val device = app.device
        val policy = app.getSystemService(DevicePolicyManager::class.java)
        val admin = ComponentName(app, Administrator::class.java)
        val network = app.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION")
        val direct = network.allNetworks.first {
            network.getNetworkCapabilities(it)?.run {
                hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) && hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            } == true
        }

        suspend fun rules(locked: Boolean, vpn: String? = if (locked) app.packageName else null) {
            withTimeout(15_000) {
                while (true) {
                    val set = policy.getUserRestrictions(admin)
                    if (phoneRules(Build.VERSION.SDK_INT).all { set.getBoolean(it) == locked } &&
                        policy.getAlwaysOnVpnPackage(admin) == vpn &&
                        policy.isAlwaysOnVpnLockdownEnabled(admin) == locked &&
                        policy.isUninstallBlocked(admin, app.packageName) == locked &&
                        (app.packageName in policy.getUserControlDisabledPackages(admin)) == locked) break
                    delay(250)
                }
            }
        }

        var step = "opening"
        val picture = try {
            check(policy.isDeviceOwnerApp(app.packageName))
            val activity = runner.startActivitySync(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            device.turnOn()
            rules(false)
            step = "locking"
            device.lock("2468")
            check(device.state.value.locked)
            rules(true)
            device.turnOff()
            check(device.state.value.problem == Problem.LockHeld)
            device.leave()
            check(device.state.value.problem == Problem.LockHeld && device.state.value.joined)
            delay(1_000)
            // UiAutomation lives in adb's shell process, which may already be gone.
            val view = activity.window.decorView
            val locked = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
            val result = CompletableDeferred<Int>()
            PixelCopy.request(activity.window, locked, { result.complete(it) }, Handler(Looper.getMainLooper()))
            check(withTimeout(5_000) { result.await() } == PixelCopy.SUCCESS)
            step = "unlocking"
            device.unlock("1111")
            check(device.state.value.problem == Problem.LockWrong && device.state.value.locked)
            device.unlock("2468")
            check(!device.state.value.locked)
            rules(false, vpn = app.packageName)
            delay(2_000)
            device.refresh()
            check(device.state.value.connected) // unlocking alone must not end filtering
            step = "locking again"
            device.lock("2468")
            check(device.state.value.locked)
            rules(true)
            step = "removing while locked"
            val count = Outside(app).open(URL("http://10.0.2.2:18080/remove-all")).getInputStream().bufferedReader().use { it.readText() }
            check(count.trim() == "0")
            withTimeout(65_000) {
                while (!device.state.value.removed) { device.refresh(); delay(1_000) }
            }
            check(!device.state.value.locked)
            rules(false)
            device.leave()
            check(!device.state.value.joined && device.state.value.problem == null)
            locked
        } catch (error: Throwable) {
            direct.socketFactory.createSocket("10.0.2.2", 18081).use {
                it.getOutputStream().write("Failure $step ${error.javaClass.simpleName} ${device.state.value}".toByteArray())
            }
            throw error
        }
        direct.socketFactory.createSocket("10.0.2.2", 18081).use {
            check(picture.compress(Bitmap.CompressFormat.PNG, 100, it.getOutputStream()))
        }
    }
}
