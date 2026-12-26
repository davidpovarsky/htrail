package com.davidpovarsky.pureline

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLException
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
                }
                device.refresh()
                with(device.state.value) { "${Sentence.of(this)} joined=$joined level=$level leftover=$leftover problem=$problem" }
            }
            answer.resultData = result.getOrElse { it.javaClass.name }
            answer.finish()
        }
    }

    /** One new request, as an app that accepts only the system's certificates makes it, or one that accepts the filter's too. */
    private fun page(address: String, pem: String?): String {
        val connection = URL(address).openConnection() as HttpsURLConnection
        pem?.let { connection.sslSocketFactory = AndroidCertificates.sockets(it) }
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

    private companion object { var certificate: String? = null }
}
