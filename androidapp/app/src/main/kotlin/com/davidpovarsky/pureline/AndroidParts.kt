package com.davidpovarsky.pureline

import android.app.Application
import android.content.ContentValues
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.IBinder
import android.provider.MediaStore
import android.util.Base64
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import androidx.core.graphics.drawable.toBitmap
import androidx.core.net.toUri
import com.wireguard.android.backend.GoBackend
import com.wireguard.config.Config
import java.io.File
import java.net.Proxy
import java.net.URL
import java.net.URLConnection
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.text.Collator
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import com.wireguard.android.backend.Tunnel as WireGuard

class App : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    lateinit var device: Device
        private set
    lateinit var managed: Managed
        private set

    override fun onCreate() {
        super.onCreate()
        val outside = Outside(this)
        device = Device(WireGuardTunnel(this), AndroidCertificates, FileVault(this), { JoinClient(joinAddress(), open = outside::open) }, Health::ready)
        GoBackend.setAlwaysOnCallback { scope.launch { device.startedBySystem() } }
        scope.launch { Screen.running.collect(device::screenCheck) }
        scope.launch { device.state.collect { Screen.open.value = it.open } }
        managed = Managed(this)
        scope.launch {
            combine(managed.owner, device.state) { owner, state -> listOf(owner, state.locked, state.open, state.joined) to state }.distinctUntilChangedBy { it.first }
                .collect { (_, state) -> managed.follow(state.locked, state.open, device.certificate()) }
        }
        // Also with the window closed: a changed level, a removal, and a locked connection that somebody stopped.
        scope.launch { while (true) { delay(60_000); managed.look(); if (device.state.value.joined) device.refresh() } }
    }

    /** A test build can join a service on the computer it is tested from. */
    private fun joinAddress() =
        (if (BuildConfig.DEBUG) android.provider.Settings.Global.getString(contentResolver, "pureline_join") else null) ?: BuildConfig.JOIN_URL
}

/**
 * Around our own tunnel, which Android allows only to the app that runs it. The server closes the tunnel of a removed device and answers
 * nothing to a blocked one, so through it neither would learn that it was removed or opened again.
 */
class Outside(context: Context) {
    private val networks = context.getSystemService(ConnectivityManager::class.java)

    fun open(address: URL): URLConnection {
        @Suppress("DEPRECATION") // the callback replacement would have to run all the time for one question a minute
        val direct = networks.allNetworks.firstOrNull {
            networks.getNetworkCapabilities(it)?.run {
                hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) && hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            } == true
        }
        return direct?.openConnection(address, Proxy.NO_PROXY) ?: address.openConnection()
    }
}

/** The apps the person can open with the screen check. Not browsers: they accept the certificate, and the ordinary filter is better. */
class Apps(context: Context) {
    class One(val id: String, val name: String, val icon: Bitmap)
    private val packages = context.packageManager
    private val own = context.packageName

    fun all(): List<One> {
        // An address no app claims for itself is opened only by browsers.
        val page = Intent(Intent.ACTION_VIEW, "https://pureline.invalid".toUri()).addCategory(Intent.CATEGORY_BROWSABLE)
        val browsers = packages.queryIntentActivities(page, PackageManager.MATCH_ALL).map { it.activityInfo.packageName }.toSet()
        return packages.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .map { it.activityInfo.applicationInfo }.distinctBy { it.packageName }
            .filter { it.packageName != own && it.packageName !in browsers }
            .map { One(it.packageName, packages.getApplicationLabel(it).toString(), packages.getApplicationIcon(it).toBitmap(96, 96)) }
            .sortedWith(compareBy(Collator.getInstance()) { it.name })
    }
}

/** WireGuard's own library: Android's VPN service, and blocking of what the tunnel does not carry. */
class WireGuardTunnel(private val context: Context) : Tunnel {
    private val backend = GoBackend(context)
    private val name = object : WireGuard {
        override fun getName() = "Pureline"
        override fun onStateChange(newState: WireGuard.State) = Unit
    }
    /**
     * Keeps the library's service alive while filtering is on. To change the apps the library closes the tunnel and opens another in the same
     * service, but closing also ends the service, a moment later, and that silently closed the new tunnel too: no filtering at all.
     */
    private var held = false
    private val hold = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName, binder: IBinder) = Unit
        override fun onServiceDisconnected(name: ComponentName) = Unit
    }
    override val up get() = backend.getState(name) == WireGuard.State.UP
    override fun start(configuration: String, around: Set<String>) {
        // An app that was removed from the phone meanwhile would stop the whole connection.
        val present = around.filter { it != context.packageName && runCatching { context.packageManager.getPackageInfo(it, 0) }.isSuccess }
        val text = if (present.isEmpty()) configuration else configuration.replaceFirst("[Interface]", "[Interface]\nExcludedApplications = ${present.joinToString(", ")}")
        if (!held) held = context.bindService(Intent(context, GoBackend.VpnService::class.java), hold, Context.BIND_AUTO_CREATE)
        backend.setState(name, WireGuard.State.UP, text.byteInputStream().use(Config::parse))
    }
    override fun stop() {
        backend.setState(name, WireGuard.State.DOWN, null)
        if (held) { held = false; context.unbindService(hold) }
    }
}

/** Membership, encrypted with a key that never leaves the device's protected key store. */
class FileVault(context: Context) : Vault {
    private val file = AtomicFile(File(context.noBackupFilesDir, "membership"))

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey("pureline", null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder("pureline", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }

    override fun load(): Saved = try {
        if (!file.baseFile.exists()) Saved() else {
            val bytes = file.readFully()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes, 0, 12))
            val json = JSONObject(String(cipher.doFinal(bytes, 12, bytes.size - 12)))
            Saved(json.optJSONObject("member")?.let {
                Membership(it.getString("token"), it.getString("certificate"), it.getString("person"), it.getString("level"),
                    it.getString("configuration"), it.getBoolean("wanted"))
            }, if (json.has("old")) json.getString("old") else null, json.optJSONObject("lock")?.let {
                CodeLock(Base64.decode(it.getString("salt"), 0), Base64.decode(it.getString("hash"), 0), it.getInt("wrong"), it.getLong("until"))
            }, json.optJSONArray("chosen")?.let { list -> List(list.length(), list::getString).toSet() }.orEmpty())
        }
    } catch (error: Exception) {
        Log.write(error) // unreadable, for example after a restore: join again
        Saved()
    }

    override fun save(value: Saved) {
        val json = JSONObject()
        value.member?.let {
            json.put("member", JSONObject().put("token", it.token).put("certificate", it.certificate).put("person", it.person)
                .put("level", it.level).put("configuration", it.configuration).put("wanted", it.wanted))
        }
        value.oldCertificate?.let { json.put("old", it) }
        value.lock?.let {
            json.put("lock", JSONObject().put("salt", Base64.encodeToString(it.salt, Base64.NO_WRAP)).put("hash", Base64.encodeToString(it.hash, Base64.NO_WRAP))
                .put("wrong", it.wrong).put("until", it.until))
        }
        json.put("chosen", JSONArray(value.chosen))
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        val bytes = cipher.iv + cipher.doFinal(json.toString().toByteArray())
        val stream = file.startWrite()
        try { stream.write(bytes); file.finishWrite(stream) } catch (error: Exception) { file.failWrite(stream); throw error }
    }
}

object AndroidCertificates : Certificates {
    private fun read(pem: String) = CertificateFactory.getInstance("X.509").generateCertificate(pem.byteInputStream()) as X509Certificate
    private fun known() = KeyStore.getInstance("AndroidCAStore").apply { load(null) }

    override fun trusted(pem: String): Boolean = try { known().getCertificateAlias(read(pem)) != null } catch (error: Exception) { Log.write(error); false }

    /** Since Android 11 an app cannot offer a certificate; the person installs it in Settings, from the Downloads folder. */
    fun saveToDownloads(context: Context, pem: String) {
        val files = context.contentResolver
        val folder = MediaStore.Downloads.EXTERNAL_CONTENT_URI
        files.delete(folder, "${MediaStore.Downloads.DISPLAY_NAME} = ?", arrayOf(FILE)) // only this app's own earlier copy
        val place = files.insert(folder, ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, FILE)
            put(MediaStore.Downloads.MIME_TYPE, "application/x-x509-ca-cert")
        }) ?: throw IllegalStateException("downloads")
        files.openOutputStream(place)!!.use { it.write(pem.toByteArray()) }
    }

    const val FILE = "Pureline.crt"
}

object Log {
    /** Only the kind and place of a failure: messages can hold addresses. */
    fun write(error: Throwable) {
        runCatching { android.util.Log.w("Pureline", error.javaClass.name + error.stackTrace.take(8).joinToString("") { "\n  at $it" }) }
    }
}
