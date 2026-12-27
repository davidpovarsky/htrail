package com.davidpovarsky.pureline

import com.wireguard.crypto.KeyPair
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

enum class Phase { Off, Connecting, Checking, On, Unconfirmed, Failed }

/** What to do with an app that cannot be filtered. */
enum class Decision { Block, Screen, Open }

/** What the screen needs to know. */
data class State(
    val joined: Boolean = false, val phase: Phase = Phase.Off, val trusted: Boolean = false, val removed: Boolean = false,
    val person: String = "", val level: String = "", val busy: Boolean = false, val problem: Problem? = null,
    /** The certificate of an account this device left is still approved; Android lets only the person remove it. */
    val leftover: Boolean = false,
    val locked: Boolean = false,
    /** Apps the person chose to open with the screen check, because they refuse the certificate. */
    val chosen: Set<String> = emptySet(),
    /** Those of them that go around the filter now. */
    val open: Set<String> = emptySet(),
    /** The screen check is running, so a chosen app may be opened. */
    val checking: Boolean = false,
    /** The server has the list of apps that cannot be filtered; an older one does not. */
    val offersApps: Boolean = false,
)

data class Membership(
    val token: String, val certificate: String, val person: String, val level: String,
    /** WireGuard's settings, with the private key. */
    val configuration: String,
    /** The person's last choice, for when Android starts the VPN by itself. */
    val wanted: Boolean,
)

data class Saved(val member: Membership? = null, val oldCertificate: String? = null, val lock: CodeLock? = null, val chosen: Set<String> = emptySet())

interface Tunnel {
    val up: Boolean
    /** `around`: apps that do not go through the tunnel. */
    fun start(configuration: String, around: Set<String>)
    fun stop()
}
interface Certificates { fun trusted(pem: String): Boolean }
interface Vault { fun load(): Saved; fun save(value: Saved) }

/** This device's membership and connection. One operation at a time. */
class Device(
    private val tunnel: Tunnel, private val certificates: Certificates, private val vault: Vault,
    /** Always speaks around the tunnel: a removed or blocked device gets no answer through it. */
    private val service: () -> JoinClient,
    private val health: () -> Boolean,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private val gate = Mutex()
    private var saved = vault.load()
    private var removed = false
    private var busy = false
    private var starting = false
    private var failed = false
    private var answered = false
    private var silent = 0
    private var problem: Problem? = null
    private var levelRead = 0L
    private var checking = false
    @Volatile private var offersApps = false
    private var open = emptySet<String>()
    private val shown = MutableStateFlow(State())
    val state: StateFlow<State> = shown

    init { publish() }

    @Synchronized private fun publish() {
        val member = saved.member
        shown.value = State(
            joined = member != null,
            phase = when {
                starting -> Phase.Connecting
                tunnel.up -> if (answered) Phase.On else if (silent < 3) Phase.Checking else Phase.Unconfirmed
                failed -> Phase.Failed
                else -> Phase.Off
            },
            trusted = member != null && certificates.trusted(member.certificate),
            removed = removed, person = member?.person.orEmpty(), level = member?.level.orEmpty(), busy = busy, problem = problem,
            leftover = saved.oldCertificate?.let(certificates::trusted) == true,
            locked = locked, chosen = saved.chosen, open = if (tunnel.up) open else emptySet(), checking = checking, offersApps = offersApps,
        )
    }

    private fun save(value: Saved) { vault.save(value); saved = value }

    /** Removal from the account opens the lock, so a forgotten code can always be solved by whoever manages the account. */
    private val locked get() = saved.lock != null && saved.member != null && !removed
    private fun needsUnlocked() { if (locked) throw PurelineException(Problem.LockHeld) }

    suspend fun join(code: String, name: String) = work {
        if (saved.member != null) return@work
        val client = service()
        val keys = KeyPair()
        val joined = client.join(code, keys.publicKey.toBase64(), name)
        try {
            val configuration = configuration(joined, keys.privateKey.toBase64())
            val (person, level) = client.read(joined.token)
            val old = saved.oldCertificate.takeIf { it != joined.certificate }
            save(Saved(Membership(joined.token, joined.certificate, person, level, configuration, wanted = true), old, chosen = saved.chosen))
        } catch (error: Exception) {
            // The code is spent, so a half-joined device must not stay on the server.
            try { client.leave(joined.token) } catch (_: PurelineException) { }
            throw error
        }
        removed = false
        levelRead = 0 // the next check asks at once whether the server has the list of apps
        connect()
    }

    suspend fun turnOn() = work {
        val member = saved.member ?: return@work
        save(saved.copy(member = member.copy(wanted = true)))
        connect()
    }

    suspend fun turnOff() = work {
        needsUnlocked()
        saved.member?.let { save(saved.copy(member = it.copy(wanted = false))) }
        tunnel.stop()
        failed = false
    }

    /** Android started the VPN by itself, after a restart or a closed app. */
    suspend fun startedBySystem() = work { if (saved.member?.wanted == true && !tunnel.up) connect() }

    /**
     * Outside the tunnel: the server closes it while removing the device, so an answer through it never arrives.
     * If the server cannot be told, filtering comes back, because a device it still knows could not join again cleanly.
     */
    suspend fun leave() = work {
        val member = saved.member ?: return@work
        needsUnlocked()
        val connected = tunnel.up
        if (connected) tunnel.stop()
        try { leaveOutside(member.token) } catch (error: PurelineException) {
            if (error.problem != Problem.Removed) {
                if (connected) connect()
                throw error
            }
        }
        save(Saved(null, member.certificate.takeIf(certificates::trusted), chosen = saved.chosen))
        removed = false
        offersApps = false
        failed = false
    }

    suspend fun lock(code: String) = work {
        needsUnlocked()
        // Locking a device that does not filter yet would keep it that way.
        if (saved.member?.let { tunnel.up && certificates.trusted(it.certificate) } != true) throw PurelineException(Problem.LockNotReady)
        save(saved.copy(lock = CodeLock.create(code)))
    }

    suspend fun unlock(code: String) = work {
        val lock = saved.lock ?: return@work
        if (lock.until > clock()) throw PurelineException(Problem.LockWait)
        val opens = lock.opens(code)
        save(saved.copy(lock = if (opens) null else lock.afterWrong(clock())))
        if (!opens) throw PurelineException(Problem.LockWrong)
    }

    suspend fun choose(apps: Set<String>) = work {
        // Choosing fewer apps only filters more.
        if (!saved.chosen.containsAll(apps)) needsUnlocked()
        save(saved.copy(chosen = apps))
        reopen()
    }

    /** The apps that cannot be filtered, or null when the list cannot be read now. */
    suspend fun unfiltered(): AppList? = withContext(Dispatchers.IO) {
        val member = saved.member ?: return@withContext null
        try {
            service().apps(member.token).also { if (saved.member?.token == member.token) offersApps = true }
        } catch (_: PurelineException) { null }
    }

    /**
     * The list as it is afterwards, and whether the choice was kept. `Screen` stays blocked on the server, because the
     * app goes around the tunnel only while the screen check runs; without the check it must not open.
     */
    suspend fun decide(app: UnfilteredApp, decision: Decision): Pair<AppList?, Boolean> {
        val choice = if (decision == Decision.Open) "open" else "block"
        var kept = false
        withContext(Dispatchers.IO) {
            gate.withLock {
                val member = saved.member
                if (member == null || locked) return@withLock
                // Going back behind the filter comes first, so that a failure below never leaves an app open.
                if (decision != Decision.Screen && saved.chosen.any(app.packages::contains)) {
                    save(saved.copy(chosen = saved.chosen - app.packages))
                    runCatching(::reopen).onFailure { if (it is Exception) Log.write(it) else throw it }
                }
                try { service().choose(member.token, app.id, choice) } catch (_: PurelineException) { }
            }
        }
        val now = unfiltered() // always read again: the answer to a saved choice can get lost
        kept = !locked && now?.apps?.any { it.id == app.id && it.choice == choice } == true
        if (kept && decision == Decision.Screen) work(quiet = true) { save(saved.copy(chosen = saved.chosen + app.packages)); reopen() }
        publish()
        return now to kept
    }

    /** The screen check started or stopped. Without it the chosen apps go back behind the filter. */
    suspend fun screenCheck(on: Boolean) = work(quiet = true) { checking = on; reopen() }

    /** Only a filtered person's apps go around the filter; a blocked one's would otherwise have internet. */
    private fun allowed() = saved.chosen.takeIf { checking && !removed && saved.member?.level !in listOf("none", "blocked") }.orEmpty()

    private fun reopen() { if (tunnel.up && allowed() != open) connect() }

    suspend fun saveCertificate(write: (String) -> Unit) = work { saved.member?.let { write(it.certificate) } }

    fun certificate() = saved.member?.certificate

    suspend fun refused() = work { throw PurelineException(Problem.VpnRefused) }

    /** Called every few seconds: the filter's own answer, and now and then the level. */
    suspend fun refresh() = withContext(Dispatchers.IO) {
        if (tunnel.up) {
            answered = health()
            silent = if (answered) 0 else silent + 1
        } else { answered = false; silent = 0 }
        if (saved.oldCertificate?.let(certificates::trusted) == false && !busy) save(saved.copy(oldCertificate = null))

        if (locked && saved.member?.wanted == true && !tunnel.up && !busy) work(quiet = true) { connect() }
        val current = saved.member
        if (current != null && !busy && now() - levelRead >= 30_000) {
            levelRead = now()
            try {
                val (person, level) = service().read(current.token)
                removed = false
                if (level == "high" && !offersApps) unfiltered()
                gate.withLock {
                    val latest = saved.member
                    if (latest?.token == current.token && (person != latest.person || level != latest.level))
                        save(saved.copy(member = latest.copy(person = person, level = level)))
                    reopen()
                }
            } catch (error: PurelineException) {
                if (error.problem == Problem.Removed) gate.withLock { removed = true; reopen() } // offline: keep the last known level
            }
        }
        publish()
    }

    private fun leaveOutside(token: String) {
        val client = service()
        repeat(2) { // the ordinary network may need a moment after the tunnel
            try { return client.leave(token) } catch (error: PurelineException) { if (error.problem != Problem.Unreachable) throw error }
            Thread.sleep(1_000)
        }
        client.leave(token)
    }

    private fun connect() {
        answered = false; silent = 0; failed = true; starting = true
        publish()
        try {
            val around = allowed()
            tunnel.start(saved.member!!.configuration, around)
            open = around
            failed = false
        } finally { starting = false }
    }

    /** Quiet: nobody asked for it on screen, so an earlier message stays. */
    private suspend fun work(quiet: Boolean = false, operation: () -> Unit) = withContext(Dispatchers.IO) {
        gate.withLock {
            busy = true
            if (!quiet) problem = null
            publish()
            try { operation() }
            catch (error: CancellationException) { throw error }
            catch (error: PurelineException) { problem = error.problem }
            catch (error: Exception) { Log.write(error); problem = Problem.System }
            finally { busy = false; publish() }
        }
    }

    companion object {
        private fun now() = System.nanoTime() / 1_000_000 + 60_000

        fun configuration(joined: Joined, privateKey: String): String {
            // The text is line based, so a line break in an answer could add settings of its own.
            val values = with(joined) { listOf(address, dns, endpoint, serverPublicKey) + allowedIps }
            // Without the default route Android would let traffic around the tunnel.
            if (values.any { v -> v.any { it.isISOControl() || it == '#' } } || "0.0.0.0/0" !in joined.allowedIps)
                throw PurelineException(Problem.Rejected)
            return """
                [Interface]
                PrivateKey = $privateKey
                Address = ${joined.address}/32
                DNS = ${joined.dns}
                MTU = 1280
                [Peer]
                PublicKey = ${joined.serverPublicKey}
                AllowedIPs = ${joined.allowedIps.joinToString(", ")}
                Endpoint = ${joined.endpoint}
                PersistentKeepalive = 25
            """.trimIndent()
        }
    }
}
