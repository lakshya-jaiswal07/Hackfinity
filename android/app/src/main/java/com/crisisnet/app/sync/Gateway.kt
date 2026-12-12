package com.crisisnet.app.sync

import com.crisisnet.app.data.MeshRepository
import com.crisisnet.app.data.Settings
import com.crisisnet.app.model.SyncRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * When this phone has internet it becomes a gateway: it uploads every message it
 * carries (its own and other people's) and downloads the control room's ACKs,
 * which then spread back into the mesh.
 */
class Gateway(private val repo: MeshRepository, private val settings: Settings, private val api: Api) {
    sealed interface Result {
        data class Done(val uploaded: Int, val newAcks: Int) : Result
        data class Skipped(val why: String) : Result
        data class Failed(val error: String) : Result
    }

    private val mutex = Mutex()

    suspend fun syncOnce(): Result = mutex.withLock {
        if (settings.relayOnly.value) return Result.Skipped("relay-only mode is on")
        withContext(Dispatchers.IO) {
            try {
                if (settings.serverKey.value == null || settings.serverEncKey.value == null) {
                    val keys = api.serverKey()
                    settings.setServerKey(keys.publicKey) // lets us verify ACK signatures from now on
                    keys.encryptionKey?.let(settings::setServerEncKey) // and seal our SOS location + note
                }
                var uploaded = 0
                var newAcks = 0
                repeat(MAX_ROUNDS) {
                    val pending = repo.pendingUpload(BATCH)
                    val res = api.sync(SyncRequest(settings.deviceId, settings.lastAckSync, pending))
                    repo.receiveReceipt(res.accepted + res.duplicates, fromPeer = null) // "delivered" + tell neighbours
                    repo.drop(res.rejected.mapNotNull { it.id })
                    res.acks.forEach { if (repo.receiveAck(it, fromPeer = null)) newAcks++ }
                    settings.lastAckSync = res.serverTime
                    uploaded += pending.size
                    if (pending.size < BATCH) {
                        settings.setLastSync("${time()} · sent $uploaded · $newAcks new ACK(s)")
                        return@withContext Result.Done(uploaded, newAcks)
                    }
                }
                settings.setLastSync("${time()} · sent $uploaded · $newAcks new ACK(s)")
                Result.Done(uploaded, newAcks)
            } catch (e: Exception) {
                settings.setLastSync("${time()} · failed: ${e.message?.take(80)}")
                Result.Failed(e.message ?: e.javaClass.simpleName)
            }
        }
    }

    private fun time() = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())

    companion object {
        private const val BATCH = 500   // server limit per request
        private const val MAX_ROUNDS = 5
    }
}
