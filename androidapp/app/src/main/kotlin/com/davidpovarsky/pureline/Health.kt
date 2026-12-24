package com.davidpovarsky.pureline

import java.io.IOException
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL
import java.security.SecureRandom
import kotlin.math.abs
import org.json.JSONException
import org.json.JSONObject

/** Asks the filter itself, through the tunnel. The address is reserved and exists nowhere else. */
object Health {
    fun ready(): Boolean {
        val nonce = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
        val connection = URL("http://192.0.2.2/.well-known/pureline/health?nonce=$nonce").openConnection(Proxy.NO_PROXY) as HttpURLConnection
        return try {
            connection.connectTimeout = 8_000
            connection.readTimeout = 8_000
            connection.instanceFollowRedirects = false
            connection.setRequestProperty("Connection", "close") // a connection from before a reconnect would hang
            if (connection.responseCode != 200 || connection.getHeaderField("Cache-Control")?.contains("no-store") != true) return false
            val bytes = ByteArray(513)
            var size = 0
            connection.inputStream.use { while (size < bytes.size) { val n = it.read(bytes, size, bytes.size - size); if (n < 0) break; size += n } }
            size <= 512 && valid(String(bytes, 0, size), nonce, System.currentTimeMillis() / 1000)
        } catch (_: IOException) {
            false
        } finally {
            connection.disconnect()
        }
    }

    fun valid(text: String, nonce: String, now: Long): Boolean = try {
        val root = JSONObject(text)
        root.getInt("schema") == 1 && root.getString("nonce") == nonce && root.get("ready") == true &&
            Regex("[0-9a-f]{64}").matches(root.getString("runtime_manifest")) &&
            abs(now - root.getLong("timestamp")) <= 15 &&
            root.getJSONObject("coverage").getString("ipv4") == "filtered"
    } catch (_: JSONException) {
        false
    }
}
