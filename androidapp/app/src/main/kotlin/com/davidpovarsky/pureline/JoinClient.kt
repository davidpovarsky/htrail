package com.davidpovarsky.pureline

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocketFactory
import org.json.JSONException
import org.json.JSONObject

enum class Problem { NotOpen, BadCode, Rejected, Unreachable, Removed, System, VpnRefused }

/** A failure with a text for the person. */
class PurelineException(val problem: Problem) : Exception(problem.name)

data class Joined(
    val address: String, val token: String, val dns: String, val endpoint: String,
    val serverPublicKey: String, val certificate: String, val allowedIps: List<String>,
)

/** Talks to the join service (server/pureline-devices/service.py). See docs/PLATFORM_APPS.md. */
class JoinClient(address: String?, local: Boolean = BuildConfig.DEBUG, private val sockets: SSLSocketFactory? = null) {
    private val base: URI

    init {
        // Only HTTPS: the answer holds the certificate this device is asked to trust.
        val url = runCatching { URI(address ?: "") }.getOrNull()
        val allowed = url?.host != null && (url.scheme == "https" || local && url.scheme == "http" && url.host == "127.0.0.1")
        if (!allowed) throw PurelineException(Problem.NotOpen)
        base = url
    }

    fun join(code: String, publicKey: String, name: String): Joined {
        val body = JSONObject().put("code", clean(code)).put("public_key", publicKey).put("name", name.take(60)).put("platform", "android")
        return parse(send("POST", "/v1/enroll", null, body)) {
            val ips = it.getJSONArray("allowed_ips")
            Joined(
                it.getString("address"), it.getString("token"), it.getString("dns"), it.getString("endpoint"),
                it.getString("server_public_key"), it.getString("certificate"), List(ips.length(), ips::getString),
            )
        }
    }

    /** The person's name and level. */
    fun read(token: String): Pair<String, String> =
        parse(send("GET", "/v1/device", token)) { it.getString("person") to it.getString("level") }

    fun leave(token: String) { send("DELETE", "/v1/device", token) }

    private fun <T> parse(text: String, read: (JSONObject) -> T): T =
        try { read(JSONObject(text)) } catch (_: JSONException) { throw PurelineException(Problem.Rejected) }

    private fun send(method: String, path: String, token: String?, body: JSONObject? = null): String {
        val connection = base.resolve(path).toURL().openConnection() as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.connectTimeout = 15_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false // a token must not travel to another address
            if (sockets != null) (connection as? HttpsURLConnection)?.sslSocketFactory = sockets
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                val bytes = body.toString().toByteArray()
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(bytes.size) // the service needs a Content-Length
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(bytes) }
            }
            return when (connection.responseCode) {
                in 200..299 -> connection.inputStream.bufferedReader().use { it.readText() }
                400 -> {
                    val answer = connection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                    val bad = runCatching { JSONObject(answer).getString("error") }.getOrNull() == "bad_code"
                    throw PurelineException(if (bad) Problem.BadCode else Problem.Rejected)
                }
                401 -> throw PurelineException(Problem.Removed)
                else -> throw PurelineException(Problem.Unreachable)
            }
        } catch (_: IOException) {
            throw PurelineException(Problem.Unreachable)
        } finally {
            connection.disconnect()
        }
    }

    companion object {
        fun clean(code: String) = code.uppercase(java.util.Locale.ROOT).filter { it in 'A'..'Z' || it in '0'..'9' }
    }
}
