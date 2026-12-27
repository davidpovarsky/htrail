package com.davidpovarsky.pureline

import java.io.File
import java.net.URI
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Test

class DeviceTest {
    private class FakeTunnel : Tunnel {
        override var up = false
        var configuration: String? = null
        var refuses = false
        var around = emptySet<String>()
        override fun start(configuration: String, around: Set<String>) { check(!refuses); this.configuration = configuration; this.around = around; up = true }
        override fun stop() { up = false }
    }
    private class FakeCertificates : Certificates { val known = mutableSetOf<String>(); override fun trusted(pem: String) = pem in known }
    private class FakeVault : Vault { var value = Saved(); var refuses = false
        var unreadable = false
        override fun load(): Saved { check(!unreadable); return value }
        override fun save(value: Saved) { check(!refuses); this.value = value } }

    /** The real join service (server/pureline-devices) on this computer, with a stand-in for its tunnel. */
    private class Server : AutoCloseable {
        private val folder = Files.createTempDirectory("pureline").toFile()
        private val process: Process
        val url: String
        val codes: List<String>
        init {
            val pem = File(folder, "ca.pem").apply { writeText(PEM) }
            val ready = File(folder, "ready.json")
            process = ProcessBuilder(System.getenv("PURELINE_PYTHON") ?: "python3", "-B",
                "${System.getenv("PURELINE_ROOT")}/macapp/Tests/join_service.py", pem.path, ready.path).redirectErrorStream(true).start()
            var tries = 0
            while (!(ready.exists() && ready.readText().endsWith("}")) && process.isAlive && tries++ < 200) Thread.sleep(50)
            check(process.isAlive) { process.inputStream.bufferedReader().readText() }
            val json = JSONObject(ready.readText())
            url = json.getString("url")
            codes = json.getJSONArray("codes").let { List(it.length(), it::getString) }
        }
        fun count() = URI("$url/count").toURL().readText()
        override fun close() { process.destroyForcibly().waitFor(5, TimeUnit.SECONDS); folder.deleteRecursively() }
    }

    private val tunnel = FakeTunnel()
    private val certificates = FakeCertificates()
    private val vault = FakeVault()
    private var ready = true
    private val open = lazy { Server() }
    private val server by open
    private fun device(url: String = server.url, boot: Int = 0) = Device(tunnel, certificates, vault, { JoinClient(url, local = true) }, { ready }, { time }, boot)
    private var time = 0L
    private fun Device.sentence() = Sentence.of(state.value)

    @After fun close() { if (open.isInitialized()) server.close() }

    @Test fun `joins, filters and leaves with the real service`() = runBlocking {
        val device = device()
        val code = server.codes[0]
        device.join(" ${code.take(5).lowercase()}-${code.drop(5)} ", "Phone")
        val state = device.state.value
        assertNull(state.problem)
        assertEquals(listOf("דנה", "high", Phase.Checking), listOf(state.person, state.level, state.phase))
        assertTrue("AllowedIPs = 0.0.0.0/0, ::/0" in tunnel.configuration!!)
        assertTrue("DNS = 10.0.0.53" in tunnel.configuration!!)

        device.refresh()
        assertEquals(Sentence.Approval, device.sentence()) // never "on" before the approval
        certificates.known += PEM
        device.refresh()
        assertEquals(Sentence.On, device.sentence())
        assertEquals("1", server.count())

        val again = device() // the app was closed and opened
        assertTrue(again.state.value.joined)
        again.leave()
        assertEquals("0", server.count())
        assertFalse(again.state.value.joined)
        assertFalse(tunnel.up)
        assertNull(vault.value.member)
        assertTrue(again.state.value.leftover) // Android lets only the person remove the certificate
        certificates.known.clear()
        again.refresh()
        assertEquals(Saved(), vault.value)
    }

    @Test fun `a failed join leaves nothing behind`() = runBlocking {
        vault.refuses = true
        val device = device()
        device.join(server.codes[0], "Phone")
        assertEquals(Problem.System, device.state.value.problem)
        assertEquals("0", server.count())
        assertFalse(tunnel.up)
        device.join("AAAAAAAAAA", "Phone")
        assertEquals(Problem.BadCode, device.state.value.problem)
    }

    @Test fun `leaving speaks to the server outside the tunnel, and filtering returns if it fails`() = runBlocking {
        vault.value = Saved(Membership("t", PEM, "דנה", "high", "x", wanted = true))
        val during = mutableListOf<Boolean>()
        val device = Device(tunnel, certificates, vault, { during += tunnel.up; JoinClient("http://127.0.0.1:1", local = true) }, { ready })
        device.turnOn()
        device.leave()
        assertEquals(listOf(false), during)
        assertEquals(Problem.Unreachable, device.state.value.problem)
        assertTrue(device.state.value.joined && tunnel.up)
    }

    @Test fun `removal from the account is shown and can be finished here`() = runBlocking {
        device().join(server.codes[0], "Phone")
        JoinClient(server.url, local = true).leave(vault.value.member!!.token)
        val device = device()
        device.refresh()
        assertEquals(Sentence.Removed, device.sentence())
        device.leave()
        assertFalse(device.state.value.joined)
    }

    @Test fun `a silent filter is never shown as on`() = runBlocking {
        vault.value = Saved(Membership("t", PEM, "דנה", "high", "x", wanted = true))
        certificates.known += PEM
        val device = device("http://127.0.0.1:1")
        device.turnOn()
        ready = false
        repeat(3) { device.refresh() }
        assertEquals(Sentence.Unconfirmed, device.sentence())
        device.turnOff()
        assertEquals(Sentence.Off, device.sentence())
        device.startedBySystem() // the person turned it off, so it stays off
        assertFalse(tunnel.up)
        tunnel.refuses = true
        device.turnOn()
        assertEquals(Sentence.Failed, device.sentence())
    }

    private val member = Membership("t", PEM, "דנה", "high", "x", wanted = true)
    private val offline = "http://127.0.0.1:1"

    @Test fun `a locked device cannot be turned off, removed or opened further without the code`() = runBlocking {
        vault.value = Saved(member, chosen = setOf("a", "b"))
        device(offline).lock("1234")
        assertNull(vault.value.lock) // not connected yet
        val device = device(offline)
        device.turnOn()
        device.lock("1234")
        assertEquals(Problem.LockNotReady, device.state.value.problem) // not approved yet
        certificates.known += PEM
        device.lock("123")
        assertEquals(Problem.LockShort, device.state.value.problem)
        device.lock("1234")
        assertTrue(device.state.value.locked)
        for (action in listOf<suspend () -> Unit>({ device.turnOff() }, { device.leave() }, { device.lock("5678") }, { device.choose(setOf("a", "b", "c")) })) {
            action()
            assertEquals(Problem.LockHeld, device.state.value.problem)
        }
        assertTrue(tunnel.up && device.state.value.joined)
        device.choose(setOf("a")) // fewer apps only filter more
        assertEquals(setOf("a"), vault.value.chosen)

        assertTrue(device(offline).state.value.locked) // the app was closed and opened
        tunnel.stop() // somebody stopped the VPN in Settings
        device.refresh()
        assertTrue(tunnel.up)
        device.unlock("1234")
        assertFalse(device.state.value.locked)
        device.turnOff()
        assertFalse(tunnel.up)
    }

    @Test fun `guessing the code gets slower, also after a restart`() = runBlocking {
        vault.value = Saved(member, lock = CodeLock.create("1234"))
        repeat(5) { device(offline).unlock("0000") }
        val device = device(offline)
        device.unlock("1234")
        assertEquals(Problem.LockWait, device.state.value.problem)
        time = 60_000
        device.unlock("0000")
        time = 120_000
        device.unlock("1234")
        assertEquals(Problem.LockWait, device.state.value.problem) // now two minutes
        time = 180_000
        device.unlock("1234")
        assertFalse(device.state.value.locked)
    }

    @Test fun `a corrected old date cannot renew a wait or buy guesses`() = runBlocking {
        val code = CodeLock.create("1234")
        for (date in listOf(1L, Long.MAX_VALUE)) {
            time = 90_000
            vault.value = Saved(member, lock = CodeLock(code.salt, code.hash, 5, date))
            device(offline).unlock("0000")
            assertEquals(5, vault.value.lock!!.wrong)
            time += 59_999
            device(offline).unlock("1234")
            assertNotNull(vault.value.lock)
            time++
            device(offline).unlock("1234")
            assertNull(vault.value.lock)
        }
    }

    @Test fun `five mistakes far ahead cannot charge a month or allow an immediate guess`() = runBlocking {
        vault.value = Saved(member, lock = CodeLock.create("1234"))
        val device = device(offline)
        time = 31L * 86_400_000
        repeat(5) { device.unlock("0000") }
        time = 0
        device.unlock("0000")
        assertEquals(Problem.LockWait, device.state.value.problem)
        assertEquals(5, vault.value.lock!!.wrong)
        time = 60_000
        device(offline).unlock("1234")
        assertNull(vault.value.lock)
    }

    @Test fun `a reboot counts at most one hour from boot and reopening cannot stretch it`() = runBlocking {
        var code = CodeLock.create("1234")
        repeat(20) { code = code.afterWrong(9_000_000_000L, 1) }
        vault.value = Saved(member, lock = code)
        device(offline, 2).unlock("0000")
        assertEquals(3_600_000L, vault.value.lock!!.until)
        time = 3_599_999
        device(offline, 2).unlock("1234")
        assertNotNull(vault.value.lock)
        time++
        device(offline, 2).unlock("1234")
        assertNull(vault.value.lock)
    }

    @Test fun `unreadable storage cannot replace the account and can be retried with the code`() = runBlocking {
        vault.value = Saved(member, lock = CodeLock.create("1234"))
        vault.unreadable = true
        val device = device(offline)
        device.join("AAAAAAAAAA", "Phone")
        assertTrue(device.state.value.unreadable && device.state.value.locked)
        assertEquals(Sentence.Unreadable, device.sentence())
        assertEquals(Problem.System, device.state.value.problem)
        vault.unreadable = false
        device.unlock("1234")
        assertFalse(device.state.value.locked)
        assertEquals(member, vault.value.member)
        assertNull(vault.value.lock)
    }

    @Test fun `full storage keeps the wait but cannot veto the right code`() = runBlocking {
        vault.value = Saved(member, lock = CodeLock.create("1234"))
        vault.refuses = true
        val device = device(offline)
        repeat(5) { device.unlock("0000") }
        device.unlock("1234")
        assertEquals(Problem.LockWait, device.state.value.problem)
        time = 60_000
        device.unlock("1234")
        assertFalse(device.state.value.locked)
        assertEquals(Problem.System, device.state.value.problem)
        vault.refuses = false
        device.refresh()
        assertFalse(device(offline).state.value.locked)
    }

    @Test fun `removal releases even during a wait with a full disk and survives the retry`() = runBlocking {
        device().join(server.codes[0], "Phone")
        var code = CodeLock.create("1234")
        repeat(5) { code = code.afterWrong(0, 0) }
        vault.value = vault.value.copy(lock = code, oldCertificate = "old")
        assertEquals("0", URI("${server.url}/remove-all").toURL().readText())
        vault.refuses = true
        val again = device()
        again.refresh()
        assertTrue(again.state.value.removed)
        assertFalse(again.state.value.locked || tunnel.up)
        vault.refuses = false
        again.refresh()
        val offlinePhone = device(offline)
        assertFalse(offlinePhone.state.value.locked)
        assertTrue(offlinePhone.state.value.removed)
        offlinePhone.startedBySystem()
        assertFalse(tunnel.up)
        offlinePhone.leave()
        assertFalse(offlinePhone.state.value.joined)
    }

    @Test fun `a late removal for an old token cannot unlock a new membership`() = runBlocking {
        vault.value = Saved(member)
        certificates.known += PEM
        val reading = CountDownLatch(1)
        val reply = CountDownLatch(1)
        val client = JoinClient(server.url, local = true)
        val device = Device(tunnel, certificates, vault, {
            if (reading.count > 0) {
                reading.countDown()
                check(reply.await(15, TimeUnit.SECONDS))
            }
            client
        }, { true })
        val old = launch(Dispatchers.IO) { device.refresh() }
        try {
            assertTrue(reading.await(10, TimeUnit.SECONDS))
            device.leave()
            device.join(server.codes[0], "New phone")
            device.lock("1234")
        } finally { reply.countDown() }
        old.join()
        assertTrue(device.state.value.locked)
        assertFalse(device.state.value.removed)
    }

    @Test fun `removal from the account opens the lock`() = runBlocking {
        val device = device()
        device.join(server.codes[0], "Phone")
        certificates.known += PEM
        device.lock("1234")
        assertTrue(device.state.value.locked)
        URI("${server.url}/remove-all").toURL().readText()
        val again = device()
        again.refresh()
        assertFalse(again.state.value.locked)
        again.leave()
        assertNull(vault.value.lock)
    }

    @Test fun `a chosen app goes around the filter only while the screen check runs`() = runBlocking {
        vault.value = Saved(member)
        val device = device(offline)
        device.turnOn()
        device.choose(setOf("a"))
        assertEquals(emptySet<String>(), tunnel.around)
        device.screenCheck(true)
        assertEquals(setOf("a"), tunnel.around)
        assertEquals(setOf("a"), device.state.value.open)
        device.screenCheck(false)
        assertEquals(emptySet<String>(), tunnel.around)
        assertEquals(emptySet<String>(), device.state.value.open)

        vault.value = Saved(member.copy(level = "blocked"), chosen = setOf("a"))
        val blocked = device(offline)
        blocked.turnOn()
        blocked.screenCheck(true)
        assertEquals(emptySet<String>(), tunnel.around) // blocked means blocked
    }

    @Test fun `apps that cannot be filtered are chosen here, but not while locked`() = runBlocking {
        val device = device()
        assertNull(device.unfiltered())
        device.join(server.codes[0], "Phone")
        certificates.known += PEM
        assertFalse(device.state.value.offersApps) // the screen shows the row only after the server really gave the list
        device.refresh()
        assertTrue(device.state.value.offersApps)
        val list = device.unfiltered()!!
        assertTrue(list.blocked && list.apps.size > 50 && list.apps.none { it.choice != null || it.managed }) // a new phone starts with them blocked
        fun choice(of: AppList?) = of!!.apps.single { it.id == "whatsapp" }.choice
        val app = list.apps.single { it.id == "whatsapp" }.copy(packages = setOf("com.whatsapp"))
        var (now, kept) = device.decide(app, Decision.Open)
        assertTrue(kept); assertEquals("open", choice(now))

        device.screenCheck(true)
        device.decide(app, Decision.Screen).let { now = it.first; kept = it.second }
        assertTrue(kept); assertEquals("block", choice(now)) // without the screen check it must stay closed
        assertEquals(setOf("com.whatsapp"), tunnel.around)
        device.decide(app, Decision.Block).let { now = it.first; kept = it.second }
        assertTrue(kept); assertEquals("block", choice(now)); assertEquals(emptySet<String>(), tunnel.around)
        assertFalse(device.decide(app.copy(id = "no-such-app"), Decision.Open).second)

        device.lock("1234")
        device.decide(app, Decision.Open).let { now = it.first; kept = it.second }
        assertFalse(kept); assertEquals("block", choice(now))
    }

    @Test fun `joining needs https`() {
        for (address in listOf("http://example.com", "", null, "ftp://x", "https:"))
            assertEquals(address, Problem.NotOpen, assertThrows(PurelineException::class.java) { JoinClient(address, local = true) }.problem)
        assertThrows(PurelineException::class.java) { JoinClient("http://127.0.0.1", local = false) }
    }

    @Test fun `an answer cannot add settings or drop the default route`() {
        val good = Joined("10.64.0.2", "t", "10.0.0.53", "192.0.2.1:51822", "k=", "pem", listOf("0.0.0.0/0", "::/0"))
        assertTrue("PublicKey = k=" in Device.configuration(good, "p"))
        assertThrows(PurelineException::class.java) { Device.configuration(good.copy(endpoint = "x\nExcludedApplications = a"), "p") }
        assertThrows(PurelineException::class.java) { Device.configuration(good.copy(allowedIps = listOf("10.0.0.0/8")), "p") }
    }

    @Test fun `level and removal come before on`() {
        val on = State(joined = true, phase = Phase.On, trusted = true, level = "high")
        assertEquals(Sentence.On, Sentence.of(on))
        assertEquals(Sentence.Unfiltered, Sentence.of(on.copy(level = "none", trusted = false)))
        assertEquals(Sentence.Blocked, Sentence.of(on.copy(level = "blocked")))
        assertEquals(Sentence.Removed, Sentence.of(on.copy(removed = true)))
        assertEquals(R.string.level_unknown, Sentence.level("medium"))
    }

    @Test fun `only a fresh answer from a ready filter counts`() {
        val nonce = "a".repeat(32)
        fun answer(n: String = nonce, ready: String = "true", time: Long = 1_800_000_000, ipv4: String = "filtered") =
            """{"schema":1,"nonce":"$n","ready":$ready,"runtime_manifest":"${"b".repeat(64)}","timestamp":$time,"coverage":{"ipv4":"$ipv4","ipv6":"blocked"}}"""
        assertTrue(Health.valid(answer(), nonce, 1_800_000_000))
        for (bad in listOf(answer(n = "x"), answer(ready = "false"), answer(ready = "\"true\""), answer(time = 1_799_999_900), answer(ipv4 = "open"), "{}", "[]", "<html>"))
            assertFalse(bad, Health.valid(bad, nonce, 1_800_000_000))
    }

    private companion object { const val PEM = "-----BEGIN CERTIFICATE-----\ntest\n-----END CERTIFICATE-----\n" }
}
