package com.davidpovarsky.pureline

import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/** A code chosen on this device. While it is set, filtering cannot be turned off or removed without it. Same rules as windowsapp/Pureline/Lock.cs. */
class CodeLock(val salt: ByteArray, val hash: ByteArray, val wrong: Int = 0, val until: Long = 0) {
    fun opens(code: String) = MessageDigest.isEqual(derive(code, salt), hash)

    /** Saved, so a restart does not give new guesses. After five: 1 minute, then twice as long, up to an hour. */
    fun afterWrong(now: Long): CodeLock {
        val count = wrong + 1
        return CodeLock(salt, hash, count, if (count < FREE) 0 else now + minOf(60, 1 shl minOf(6, count - FREE)) * 60_000L)
    }

    companion object {
        const val SHORTEST = 4
        const val LONGEST = 64
        private const val FREE = 5

        fun create(code: String): CodeLock {
            if (code.length !in SHORTEST..LONGEST) throw PurelineException(Problem.LockShort)
            val salt = ByteArray(16).also(SecureRandom()::nextBytes)
            return CodeLock(salt, derive(code, salt))
        }

        private fun derive(code: String, salt: ByteArray) =
            SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(PBEKeySpec(code.toCharArray(), salt, 200_000, 256)).encoded
    }
}
