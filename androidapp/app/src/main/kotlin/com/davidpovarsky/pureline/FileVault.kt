package com.davidpovarsky.pureline

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.io.RandomAccessFile
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONObject

private fun key(alias: String): SecretKey {
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    (store.getKey(alias, null) as? SecretKey)?.let { return it }
    return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
        init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
    }.generateKey()
}

/** Two authenticated copies with different Keystore keys. A failed read is never a fresh installation. */
class FileVault(folder: File, private val wasLocked: () -> Boolean = { false }, private val keys: (String) -> SecretKey = ::key) : Vault {
    private val copies = listOf(File(folder, "membership") to "pureline", File(folder, "membership.reserve") to "pureline.reserve")
    private var current: File? = null
    private var version = 0L

    override fun load(): Saved {
        // Android 10 AtomicFile could leave the previous committed record under .bak.
        val original = copies.first().first
        val backup = File(original.path + ".bak")
        if (backup.exists()) Files.move(backup.toPath(), original.toPath(), StandardCopyOption.ATOMIC_MOVE)
        var found = false
        val records = copies.mapNotNull { (file, alias) ->
            if (Files.notExists(file.toPath())) return@mapNotNull null
            found = true
            try {
                require(file.length() in 28..1_048_576)
                val (number, saved) = decode(file.readBytes(), alias)
                Triple(number, file, saved)
            } catch (error: Exception) { Log.write(error); null }
        }
        if (!found) {
            check(!wasLocked())
            return Saved()
        }
        val best = checkNotNull(records.maxByOrNull { it.first })
        version = best.first
        current = best.second
        // Repair a damaged copy or finish a write interrupted between copies.
        if (records.size < 2 || records.any { it.first != version }) {
            try { save(best.third) } catch (error: Exception) { Log.write(error) }
        }
        return best.third
    }

    override fun save(value: Saved) {
        val next = version + 1
        // Write the other copy first. Reuse its blocks even on a full disk, keeping one good copy throughout.
        for ((file, alias) in copies.sortedBy { it.first == current }) {
            try {
                val bytes = encode(value, next, alias)
                val target = if (current == null || file == current) File(file.path + ".new") else file
                RandomAccessFile(target, "rw").use {
                    it.write(bytes)
                    it.setLength(bytes.size.toLong())
                    it.fd.sync()
                }
                if (target != file) Files.move(target.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE)
                current = file
                version = next
            } catch (error: Exception) { Log.write(error) }
        }
        check(version == next)
    }

    private fun decode(bytes: ByteArray, alias: String): Pair<Long, Saved> {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, keys(alias), GCMParameterSpec(128, bytes, 0, 12))
        val json = JSONObject(String(cipher.doFinal(bytes, 12, bytes.size - 12)))
        val member = if (!json.has("member")) null else json.getJSONObject("member").let {
            Membership(it.getString("token").also { token -> require(token.isNotBlank()) },
                it.getString("certificate"), it.getString("person"), it.getString("level"),
                it.getString("configuration"), it.getBoolean("wanted"))
        }
        val lock = if (!json.has("lock")) null else json.getJSONObject("lock").let {
            require(member != null)
            CodeLock(Base64.getDecoder().decode(it.getString("salt")), Base64.getDecoder().decode(it.getString("hash")),
                it.getInt("wrong"), it.getLong("until"), if (it.has("boot")) it.getInt("boot") else null)
        }
        val chosen = json.optJSONArray("chosen")?.let { list -> List(list.length(), list::getString).toSet() }.orEmpty()
        return json.optLong("version") to Saved(member, if (json.has("old")) json.getString("old") else null,
            lock, chosen, json.optBoolean("removed"))
    }

    private fun encode(value: Saved, version: Long, alias: String): ByteArray {
        val json = JSONObject().put("version", version).put("removed", value.removed)
        value.member?.let {
            json.put("member", JSONObject().put("token", it.token).put("certificate", it.certificate).put("person", it.person)
                .put("level", it.level).put("configuration", it.configuration).put("wanted", it.wanted))
        }
        value.oldCertificate?.let { json.put("old", it) }
        value.lock?.let {
            json.put("lock", JSONObject().put("salt", Base64.getEncoder().encodeToString(it.salt)).put("hash", Base64.getEncoder().encodeToString(it.hash))
                .put("wrong", it.wrong).put("until", it.until).put("boot", it.boot))
        }
        json.put("chosen", JSONArray(value.chosen))
        val bytes = json.toString().toByteArray()
        require(bytes.size <= 1_048_576 - 28)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, keys(alias)) }
        return cipher.iv + cipher.doFinal(bytes)
    }
}
