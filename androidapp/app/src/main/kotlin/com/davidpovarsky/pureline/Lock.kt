package com.davidpovarsky.pureline

import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/** A code chosen on this device. While it is set, filtering cannot be turned off or removed without it. Same rules as windowsapp/Pureline/Lock.cs. */
class CodeLock(val salt: ByteArray, val hash: ByteArray, val wrong: Int = 0, val until: Long = 0, val boot: Int? = null) {
    init { require(salt.size == 16 && hash.size == 32 && wrong >= 0) }

    // Old versions saved a date. Convert it once. On a new boot, count from system startup, including sleep.
    fun restored(now: Long, currentBoot: Int): CodeLock {
        if (wrong < FREE) return this
        val end = when (boot) {
            null -> now + penalty(wrong)
            currentBoot -> minOf(until, now + penalty(wrong))
            else -> penalty(wrong)
        }
        return if (boot == currentBoot && end == until) this else CodeLock(salt, hash, wrong, end, currentBoot)
    }

    fun opens(code: String) = MessageDigest.isEqual(derive(code, salt), hash)

    /** Saved, so a restart does not give new guesses. After five: 1 minute, then twice as long, up to an hour. */
    fun afterWrong(now: Long, currentBoot: Int): CodeLock {
        val count = minOf(wrong, FREE + 5) + 1
        return CodeLock(salt, hash, count, if (count < FREE) 0 else now + penalty(count), currentBoot)
    }

    companion object {
        const val SHORTEST = 4
        const val LONGEST = 64
        private const val FREE = 5
        private fun penalty(count: Int) = minOf(60, 1 shl minOf(6, count - FREE)) * 60_000L

        fun create(code: String): CodeLock {
            if (code.length !in SHORTEST..LONGEST) throw PurelineException(Problem.LockShort)
            val salt = ByteArray(16).also(SecureRandom()::nextBytes)
            return CodeLock(salt, derive(code, salt))
        }

        private fun derive(code: String, salt: ByteArray) =
            SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(PBEKeySpec(code.toCharArray(), salt, 200_000, 256)).encoded
    }
}
