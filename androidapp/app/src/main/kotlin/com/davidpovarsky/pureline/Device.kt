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

/** What the screen needs to know. */
data class State(
    val joined: Boolean = false, val phase: Phase = Phase.Off, val trusted: Boolean = false, val removed: Boolean = false,
    val person: String = "", val level: String = "", val busy: Boolean = false, val problem: Problem? = null,
    /** The certificate of an account this device left is still approved; Android lets only the person remove it. */
    val leftover: Boolean = false,
)

data class Membership(
    val token: String, val certificate: String, val person: String, val level: String,
    /** WireGuard's settings, with the private key. */
    val configuration: String,
    /** The person's last choice, for when Android starts the VPN by itself. */
    val wanted: Boolean,
)

data class Saved(val member: Membership? = null, val oldCertificate: String? = null)

interface Tunnel { val up: Boolean; fun start(configuration: String); fun stop() }
interface Certificates { fun trusted(pem: String): Boolean }
interface Vault { fun load(): Saved; fun save(value: Saved) }

/** This device's membership and connection. One operation at a time. */
class Device(
    private val tunnel: Tunnel, private val certificates: Certificates, private val vault: Vault,
    /** Gets the certificate this device joined with, because inside the tunnel the filter answers with it. */
    private val service: (certificate: String?) -> JoinClient,
    private val health: () -> Boolean,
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
        )
    }

    private fun save(value: Saved) { vault.save(value); saved = value }

    suspend fun join(code: String, name: String) = work {
        if (saved.member != null) return@work
        val client = service(null)
        val keys = KeyPair()
        val joined = client.join(code, keys.publicKey.toBase64(), name)
        try {
            val configuration = configuration(joined, keys.privateKey.toBase64())
            val (person, level) = client.read(joined.token)
            val old = saved.oldCertificate.takeIf { it != joined.certificate }
            save(Saved(Membership(joined.token, joined.certificate, person, level, configuration, wanted = true), old))
        } catch (error: Exception) {
            // The code is spent, so a half-joined device must not stay on the server.
            try { client.leave(joined.token) } catch (_: PurelineException) { }
            throw error
        }
        removed = false
        levelRead = now()
        connect()
    }

    suspend fun turnOn() = work {
        val member = saved.member ?: return@work
        save(saved.copy(member = member.copy(wanted = true)))
        connect()
    }

    suspend fun turnOff() = work {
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
        val connected = tunnel.up
        if (connected) tunnel.stop()
        try { leaveOutside(member.token) } catch (error: PurelineException) {
            if (error.problem != Problem.Removed) {
                if (connected) connect()
                throw error
            }
        }
        save(Saved(null, member.certificate.takeIf(certificates::trusted)))
        removed = false
        failed = false
    }

    suspend fun saveCertificate(write: (String) -> Unit) = work { saved.member?.let { write(it.certificate) } }

    suspend fun refused() = work { throw PurelineException(Problem.VpnRefused) }

    /** Called every few seconds: the filter's own answer, and now and then the level. */
    suspend fun refresh() = withContext(Dispatchers.IO) {
        if (tunnel.up) {
            answered = health()
            silent = if (answered) 0 else silent + 1
        } else { answered = false; silent = 0 }
        if (saved.oldCertificate?.let(certificates::trusted) == false && !busy) save(saved.copy(oldCertificate = null))

        val current = saved.member
        if (current != null && !busy && now() - levelRead >= 30_000) {
            levelRead = now()
            try {
                val (person, level) = service(current.certificate).read(current.token)
                removed = false
                gate.withLock {
                    val latest = saved.member
                    if (latest?.token == current.token && (person != latest.person || level != latest.level))
                        save(saved.copy(member = latest.copy(person = person, level = level)))
                }
            } catch (error: PurelineException) {
                if (error.problem == Problem.Removed) removed = true // offline: keep the last known level
            }
        }
        publish()
    }

    private fun leaveOutside(token: String) {
        val client = service(null)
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
            tunnel.start(saved.member!!.configuration)
            failed = false
        } finally { starting = false }
    }

    private suspend fun work(operation: () -> Unit) = withContext(Dispatchers.IO) {
        gate.withLock {
            busy = true; problem = null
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
