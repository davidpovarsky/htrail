package com.davidpovarsky.pureline

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import java.net.URL
import java.security.KeyStore
import java.security.cert.CertificateFactory
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.TrustManagerFactory
import kotlinx.coroutines.launch

class AskReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as App
        val device = app.device
        val value = intent.getStringExtra("value").orEmpty()
        val answer = goAsync()
        app.scope.launch {
            val result = runCatching {
                when (intent.getStringExtra("do")) {
                    "ordinary" -> return@runCatching page(value, null)
                    "approved" -> return@runCatching page(value, certificate)
                    "join" -> { device.join(value, "Android check"); device.saveCertificate { certificate = it } }
                    "on" -> device.turnOn()
                    "off" -> device.turnOff()
                    "leave" -> device.leave()
                    "lock" -> device.lock(value)
                    "unlock" -> device.unlock(value)
                    "choose" -> device.choose(value.split(",").filter { it.isNotEmpty() }.toSet())
                    "measure" -> return@runCatching "running=${Screen.running.value} open=${Screen.open.value} ${Screen.measured}"
                }
                device.refresh()
                with(device.state.value) { "${Sentence.of(this)} joined=$joined level=$level leftover=$leftover problem=$problem locked=$locked open=${open.size}" }
            }
            answer.resultData = result.getOrElse { it.javaClass.name }
            answer.finish()
        }
    }

    /** One new request, as an app that accepts only the system's certificates makes it, or one that accepts the filter's too. */
    private fun page(address: String, pem: String?): String {
        val connection = URL(address).openConnection() as HttpsURLConnection
        pem?.let { connection.sslSocketFactory = sockets(it) }
        connection.connectTimeout = 40_000
        connection.readTimeout = 40_000
        connection.setRequestProperty("User-Agent", "Pureline check")
        connection.setRequestProperty("Connection", "close")
        return try {
            "${connection.responseCode} ${connection.getHeaderField("x-local-image-filter")}"
        } catch (_: SSLException) {
            "refused"
        } finally {
            connection.disconnect()
        }
    }

    /** Inside the tunnel the filter answers with its own certificate. */
    private fun sockets(pem: String): SSLSocketFactory {
        val system = KeyStore.getInstance("AndroidCAStore").apply { load(null) }
        val both = KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null) }
        system.aliases().asSequence().filter { it.startsWith("system:") }.forEach { both.setCertificateEntry(it, system.getCertificate(it)) }
        both.setCertificateEntry("pureline", CertificateFactory.getInstance("X.509").generateCertificate(pem.byteInputStream()))
        val managers = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(both) }.trustManagers
        return SSLContext.getInstance("TLS").apply { init(null, managers, null) }.socketFactory
    }

    private companion object { var certificate: String? = null }
}
