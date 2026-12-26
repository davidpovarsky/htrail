package com.davidpovarsky.pureline

import android.app.Application
import android.content.ContentValues
import android.content.Context
import android.provider.MediaStore
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import com.wireguard.android.backend.GoBackend
import com.wireguard.config.Config
import java.io.File
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.TrustManagerFactory
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.json.JSONObject
import com.wireguard.android.backend.Tunnel as WireGuard

class App : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    lateinit var device: Device
        private set

    override fun onCreate() {
        super.onCreate()
        device = Device(
            WireGuardTunnel(this), AndroidCertificates, FileVault(this),
            { certificate -> JoinClient(BuildConfig.JOIN_URL, sockets = certificate?.let(AndroidCertificates::sockets)) }, Health::ready,
        )
        GoBackend.setAlwaysOnCallback { scope.launch { device.startedBySystem() } }
    }
}

/** WireGuard's own library: Android's VPN service, and blocking of what the tunnel does not carry. */
class WireGuardTunnel(context: Context) : Tunnel {
    private val backend = GoBackend(context)
    private val name = object : WireGuard {
        override fun getName() = "Pureline"
        override fun onStateChange(newState: WireGuard.State) = Unit
    }
    override val up get() = backend.getState(name) == WireGuard.State.UP
    override fun start(configuration: String) {
        backend.setState(name, WireGuard.State.UP, configuration.byteInputStream().use(Config::parse))
    }
    override fun stop() { backend.setState(name, WireGuard.State.DOWN, null) }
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
            }, if (json.has("old")) json.getString("old") else null)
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

    /**
     * For our own calls to the join service. Inside the tunnel the filter answers with its certificate, which apps do not accept
     * even after the person approved it. So these calls accept the system's certificates and that one, and no other.
     */
    fun sockets(pem: String): SSLSocketFactory {
        val system = known()
        val both = KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null) }
        system.aliases().asSequence().filter { it.startsWith("system:") }.forEach { both.setCertificateEntry(it, system.getCertificate(it)) }
        both.setCertificateEntry("pureline", read(pem))
        val managers = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(both) }.trustManagers
        return SSLContext.getInstance("TLS").apply { init(null, managers, null) }.socketFactory
    }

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
