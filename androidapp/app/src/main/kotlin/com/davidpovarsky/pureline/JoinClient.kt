package com.davidpovarsky.pureline

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.net.URLConnection
import org.json.JSONException
import org.json.JSONObject

enum class Problem { NotOpen, BadCode, Rejected, Unreachable, Removed, System, VpnRefused, LockShort, LockHeld, LockWrong, LockWait, LockNotReady }

/** A failure with a text for the person. */
class PurelineException(val problem: Problem) : Exception(problem.name)

data class Joined(
    val address: String, val token: String, val dns: String, val endpoint: String,
    val serverPublicKey: String, val certificate: String, val allowedIps: List<String>,
)

/** An app the filter cannot look into. */
data class UnfilteredApp(
    val id: String, val names: Map<String, String>,
    /** block, open, or null when nobody chose yet. */
    val choice: String? = null,
    /** Chosen by whoever manages filtering, so this device cannot change it. */
    val managed: Boolean = false,
    /** Its names in Android, where they are known. */
    val packages: Set<String> = emptySet(),
)

/** `blocked`: what happens to an app nobody chose for; otherwise it works as before this list existed. */
data class AppList(val apps: List<UnfilteredApp>, val blocked: Boolean)

/** Talks to the join service (server/pureline-devices/service.py). See docs/PLATFORM_APPS.md. */
class JoinClient(address: String?, local: Boolean = BuildConfig.DEBUG, private val open: (URL) -> URLConnection = URL::openConnection) {
    private val base: URI

    init {
        // Only HTTPS: the answer holds the certificate this device is asked to trust.
        val url = runCatching { URI(address ?: "") }.getOrNull()
        val allowed = url?.host != null && (url.scheme == "https" || local && url.scheme == "http" && url.host in listOf("127.0.0.1", "10.0.2.2"))
        if (!allowed) throw PurelineException(Problem.NotOpen)
        base = url
    }

    fun join(code: String, publicKey: String, name: String): Joined {
        val body = JSONObject().put("code", clean(code)).put("public_key", publicKey).put("name", name.take(60)).put("platform", "android")
            .put("app_choices", true) // this app can show the list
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

    fun apps(token: String): AppList = parse(send("GET", "/v1/apps", token)) { answer ->
        val rows = answer.getJSONArray("apps")
        AppList(List(rows.length()) {
            val row = rows.getJSONObject(it)
            val names = row.getJSONObject("name")
            val packages = row.optJSONArray("android")
            UnfilteredApp(
                row.getString("id"), names.keys().asSequence().associateWith(names::getString),
                if (row.isNull("choice")) null else row.getString("choice"), row.getBoolean("managed"),
                packages?.let { list -> List(list.length(), list::getString).toSet() }.orEmpty(),
            )
        }, answer.getString("undecided") == "block")
    }

    fun choose(token: String, app: String, choice: String) {
        send("PUT", "/v1/apps/" + java.net.URLEncoder.encode(app, "UTF-8"), token, JSONObject().put("choice", choice))
    }

    fun leave(token: String) { send("DELETE", "/v1/device", token) }

    private fun <T> parse(text: String, read: (JSONObject) -> T): T =
        try { read(JSONObject(text)) } catch (_: JSONException) { throw PurelineException(Problem.Rejected) }

    private fun send(method: String, path: String, token: String?, body: JSONObject? = null): String {
        val connection = open(base.resolve(path).toURL()) as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.connectTimeout = 15_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false // a token must not travel to another address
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
