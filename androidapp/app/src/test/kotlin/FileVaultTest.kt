package com.davidpovarsky.pureline

import java.io.File
import java.security.KeyStoreException
import javax.crypto.KeyGenerator
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class FileVaultTest {
    @get:Rule val folder = TemporaryFolder()
    private val keys = mutableMapOf<String, javax.crypto.SecretKey>()
    private var refused: String? = null
    private fun vault() = FileVault(folder.root) { alias ->
        if (alias == refused) throw KeyStoreException()
        keys.getOrPut(alias) { KeyGenerator.getInstance("AES").generateKey() }
    }
    private val member = Membership("private token", "pem", "person", "high", "private configuration", true)
    private val locked = Saved(member, lock = CodeLock.create("1234").afterWrong(0, 2))
    private val first get() = File(folder.root, "membership")
    private val second get() = File(folder.root, "membership.reserve")

    @Test fun `one broken copy or missing key still gives both the code and the right account`() {
        vault().save(locked)
        assertEquals(2, keys.size)
        for (file in listOf(first, second)) {
            assertFalse(file.readText().contains(member.token))
            file.writeText("damage")
            val recovered = vault().load()
            assertEquals(member, recovered.member)
            assertTrue(recovered.lock!!.opens("1234"))
            assertEquals(1, recovered.lock.wrong)
            assertEquals(2, recovered.lock.boot)
        }
        refused = "pureline"
        val store = vault()
        assertTrue(store.load().lock!!.opens("1234"))
        store.save(Saved(member))
        refused = null
        assertNull(vault().load().lock)
    }

    @Test fun `an interrupted update uses the newest authenticated copy in either position`() {
        val store = vault()
        store.save(Saved(member))
        val before = first.readBytes()
        store.save(locked)
        first.writeBytes(before)
        assertTrue(vault().load().lock!!.opens("1234"))
        val old = second.readBytes()
        val again = vault()
        again.load()
        again.save(Saved(member, removed = true))
        second.writeBytes(old)
        val after = vault().load()
        assertTrue(after.removed)
        assertNull(after.lock)
    }

    @Test fun `unreadable data is not an empty phone and a surviving legacy backup counts`() {
        val store = vault()
        assertEquals(Saved(), store.load())
        assertThrows(IllegalStateException::class.java) { FileVault(folder.root, { true }).load() }
        store.save(locked)
        assertTrue(first.renameTo(File(folder.root, "membership.bak")))
        second.writeText("damage")
        assertNotNull(vault().load().lock)
        first.writeText("damage")
        second.writeText("damage")
        assertThrows(IllegalStateException::class.java) { vault().load() }
    }
}
