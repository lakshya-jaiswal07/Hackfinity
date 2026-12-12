package com.crisisnet.app.data

import com.crisisnet.app.mesh.Frame
import com.crisisnet.app.mesh.MeshRules
import com.crisisnet.app.model.Ack
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.security.DeviceKeys
import com.crisisnet.app.security.Ecdsa
import com.crisisnet.app.security.Sealer
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID
import kotlin.math.roundToLong

/** A frame to push to every connected neighbour, except the one it came from. */
data class Outgoing(val frame: Frame, val exceptPeer: String? = null)

/** Input from the SOS screen. */
data class SosDraft(val urgency: Int, val needs: List<String>, val peopleCount: Int, val note: String?)
data class Fix(val lat: Double, val lng: Double, val accuracyM: Double)

/**
 * Everything this phone knows, and every rule about storing and spreading messages.
 * Used by the UI (create SOS), the mesh (neighbours) and the gateway sync (server).
 */
class MeshRepository(
    private val dao: MessageDao,
    private val settings: Settings,
    private val keys: DeviceKeys,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private val lock = Mutex() // one writer at a time keeps "is it new?" checks race-free

    private val _outbox = MutableSharedFlow<Outgoing>(extraBufferCapacity = 512)
    /** Frames the mesh should push to neighbours right away. */
    val outbox: SharedFlow<Outgoing> = _outbox

    private val _ackForMe = MutableSharedFlow<Ack>(extraBufferCapacity = 16)
    /** ACKs that answer an SOS created on this phone ("Help is coming"). */
    val ackForMe: SharedFlow<Ack> = _ackForMe

    val deviceId get() = settings.deviceId

    fun observe(): Flow<List<StoredMessage>> = dao.observeAll()

    // ------------------------------------------------------------ created here

    suspend fun createSos(d: SosDraft, fix: Fix): MeshMessage = createLocal(
        type = "SOS", refId = null, urgency = d.urgency, needs = d.needs, people = d.peopleCount, note = d.note, fix = fix,
    )

    /** "I'm safe now" (or any later update) for an SOS sent from this phone. */
    suspend fun createStatus(refId: String, note: String, people: Int, fix: Fix): MeshMessage = createLocal(
        type = "STATUS", refId = refId, urgency = null, needs = emptyList(), people = people, note = note, fix = fix,
    )

    private suspend fun createLocal(
        type: String, refId: String?, urgency: Int?, needs: List<String>, people: Int, note: String?, fix: Fix,
    ): MeshMessage {
        val now = clock()
        val draft = MeshMessage(
            id = UUID.randomUUID().toString(),
            type = type,
            refId = refId,
            originDeviceId = deviceId,
            lat = round(fix.lat, 1e6), lng = round(fix.lng, 1e6), accuracyM = round(fix.accuracyM, 10.0),
            urgency = urgency,
            needs = needs.distinct(),
            peopleCount = people.coerceAtLeast(1),
            note = note?.trim()?.take(200)?.ifBlank { null },
            createdAt = now,
            expiresAt = now + TTL_MS,
            hopCount = 0,
            maxHops = 10,
            relayPath = listOf(deviceId),
        )
        val signed = keys.sign(draft)
        lock.withLock { dao.insert(StoredMessage.of(signed, now, from = null, mine = true)) }
        _outbox.emit(Outgoing(Frame.Msg(outbound(signed, mine = true))))
        return signed
    }

    /**
     * Our own messages are kept in plain text on this phone (for our screens and the SMS
     * fallback) but leave it sealed to the control room once we know its key, so relaying
     * phones can't read our location. Other people's messages are forwarded exactly as received.
     */
    private fun outbound(m: MeshMessage, mine: Boolean): MeshMessage =
        if (mine) Sealer.seal(m, settings.serverEncKey.value) else m

    // ------------------------------------------------------------ from the mesh

    /** A neighbour sent us a message. Stored + forwarded if new. Returns the kept copy or null. */
    suspend fun receiveMessage(m: MeshMessage, fromPeer: String): MeshMessage? {
        val kept = lock.withLock {
            val decision = MeshRules.onReceive(m, deviceId, clock(), alreadyHave = dao.get(m.id) != null)
            if (decision !is MeshRules.Decision.Keep) return null
            dao.insert(StoredMessage.of(decision.message, clock(), from = fromPeer, mine = false))
            decision.message
        }
        _outbox.emit(Outgoing(Frame.Msg(kept), exceptPeer = fromPeer))
        return kept
    }

    /**
     * An ACK from a neighbour (fromPeer) or straight from the server (fromPeer = null).
     * If we know the control room's key, forged ACKs are dropped.
     */
    suspend fun receiveAck(a: Ack, fromPeer: String?): Boolean {
        val key = settings.serverKey.value
        val verified = key != null && Ecdsa.verifyAck(a, key)
        if (key != null && !verified) return false // fake "help is coming": never show or spread it
        val mine = lock.withLock {
            if (a.expiresAt <= clock() || dao.get(a.id) != null) return false
            dao.insert(StoredMessage.of(a, clock(), from = fromPeer, verified = verified))
            dao.get(a.ackFor)?.isMine == true
        }
        _outbox.emit(Outgoing(Frame.AckMsg(a), exceptPeer = fromPeer))
        if (mine) _ackForMe.emit(a)
        return true
    }

    /** What we offer a neighbour when we connect. */
    suspend fun inventory(): Frame.Inventory = Frame.Inventory(dao.liveIds(clock(), MeshRules.MAX_INVENTORY))

    /** Frames to send to a neighbour, given its inventory: whatever it is missing, plus receipts. */
    suspend fun framesFor(peerInventory: Frame.Inventory): List<Frame> {
        val now = clock()
        val missing = MeshRules.missingFor(peerInventory.have, dao.liveIds(now, MeshRules.MAX_INVENTORY))
        val frames = mutableListOf<Frame>()
        for (chunk in missing.chunked(400)) {
            for (s in dao.getMany(chunk)) {
                s.message()?.let { frames += Frame.Msg(outbound(it, s.isMine)) }
                s.ack()?.let { frames += Frame.AckMsg(it) }
            }
        }
        dao.deliveredIds(now).chunked(400).forEach { frames += Frame.Receipt(it) }
        return frames
    }

    /** A neighbour tells us the control room already has these: mark + pass the news on. */
    suspend fun receiveReceipt(ids: List<String>, fromPeer: String?) {
        val newly = markDelivered(ids)
        if (newly.isNotEmpty()) _outbox.emit(Outgoing(Frame.Receipt(newly), exceptPeer = fromPeer))
    }

    // ------------------------------------------------------------ gateway sync

    suspend fun pendingUpload(limit: Int): List<MeshMessage> =
        dao.pendingUpload(clock(), limit).mapNotNull { s -> s.message()?.let { outbound(it, s.isMine) } }

    /** Returns the ids that were not yet marked delivered. */
    suspend fun markDelivered(ids: List<String>): List<String> = lock.withLock {
        val newly = ids.chunked(400).flatMap { c -> dao.getMany(c).filter { !it.delivered }.map { it.id } }
        newly.chunked(400).forEach { dao.markDelivered(it) }
        newly
    }

    /** The server refused these (expired / invalid): stop carrying them. */
    suspend fun drop(ids: List<String>) = lock.withLock { ids.chunked(400).forEach { dao.delete(it) } }

    suspend fun purgeExpired(): Int = lock.withLock { dao.purgeExpired(clock()) }

    suspend fun clearAll() = lock.withLock { dao.clear() }

    private fun round(x: Double, scale: Double) = (x * scale).roundToLong() / scale

    companion object {
        const val TTL_MS = 24 * 60 * 60 * 1000L
    }
}
