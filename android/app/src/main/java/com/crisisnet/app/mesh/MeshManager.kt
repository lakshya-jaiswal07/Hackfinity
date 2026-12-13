package com.crisisnet.app.mesh

import android.content.Context
import android.util.Log
import com.crisisnet.app.data.MeshRepository
import com.crisisnet.app.model.Urgency
import com.google.android.gms.nearby.Nearby
import com.google.android.gms.nearby.connection.AdvertisingOptions
import com.google.android.gms.nearby.connection.ConnectionInfo
import com.google.android.gms.nearby.connection.ConnectionLifecycleCallback
import com.google.android.gms.nearby.connection.ConnectionResolution
import com.google.android.gms.nearby.connection.DiscoveredEndpointInfo
import com.google.android.gms.nearby.connection.DiscoveryOptions
import com.google.android.gms.nearby.connection.EndpointDiscoveryCallback
import com.google.android.gms.nearby.connection.Payload
import com.google.android.gms.nearby.connection.PayloadCallback
import com.google.android.gms.nearby.connection.PayloadTransferUpdate
import com.google.android.gms.nearby.connection.Strategy
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

/**
 * The phone-to-phone mesh, built on Google Nearby Connections (it picks Bluetooth,
 * BLE or Wi-Fi by itself and works with no internet at all).
 *
 * Every phone advertises AND discovers at the same time (P2P_CLUSTER), connects to
 * whoever it finds, and gossips:
 *   1. on connect, both phones swap inventories and send each other what is missing;
 *   2. any new message is immediately pushed to all other connected neighbours.
 *
 * Demo chain mode ([chainPosition] > 0, see [ChainRules]) only lets a phone connect to the
 * phones one place before and after it, so phones lying side by side still hop in a line.
 */
class MeshManager(
    context: Context,
    private val repo: MeshRepository,
    private val scope: CoroutineScope,
    /** This phone's demo chain position, 0 = off (read each time the mesh starts). */
    private val chainPosition: () -> Int = { ChainRules.OFF },
) {
    private val client = Nearby.getConnectionsClient(context)
    @Volatile private var myPosition = ChainRules.OFF
    /** The name we advertise and connect with: device id, plus "~<position>" in chain mode. */
    private val myName get() = ChainRules.endpointName(repo.deviceId, myPosition)

    private val connected = ConcurrentHashMap<String, String>() // endpointId -> neighbour device id
    private val names = ConcurrentHashMap<String, String>()     // endpointId -> name while connecting
    private val requested = ConcurrentHashMap.newKeySet<String>()
    private val skipped = ConcurrentHashMap.newKeySet<String>()  // logged once as "not my neighbour"

    private val _peers = MutableStateFlow<List<String>>(emptyList())
    /** Device ids of neighbours we are connected to right now. */
    val peers: StateFlow<List<String>> = _peers

    private val _running = MutableStateFlow(false)
    val running: StateFlow<Boolean> = _running

    private val _log = MutableStateFlow<List<String>>(emptyList())
    /** Recent mesh events, newest first (shown on the Mesh screen). */
    val log: StateFlow<List<String>> = _log

    private var jobs = listOf<Job>()

    fun start() {
        if (_running.value) return
        _running.value = true
        myPosition = chainPosition()
        startAdvertising()
        startDiscovery()
        jobs = listOf(
            scope.launch { repo.outbox.collect { push(it.frame, it.exceptPeer) } },
            scope.launch {
                // If nobody is around, restart discovery now and then so phones that come
                // into range later are found again.
                while (isActive) {
                    delay(60_000)
                    if (connected.isEmpty()) {
                        client.stopDiscovery()
                        requested.clear()
                        startDiscovery()
                    }
                }
            },
        )
        note(if (myPosition == ChainRules.OFF) "Mesh started as ${repo.deviceId}"
             else "Mesh started as ${repo.deviceId}, chain position $myPosition")
    }

    /** Stops and starts again, e.g. after the chain position changed. No-op when the mesh is off. */
    fun restart() {
        if (!_running.value) return
        stop()
        start()
    }

    fun stop() {
        if (!_running.value) return
        jobs.forEach { it.cancel() }
        client.stopAdvertising()
        client.stopDiscovery()
        client.stopAllEndpoints()
        connected.clear(); names.clear(); requested.clear(); skipped.clear()
        publishPeers()
        _running.value = false
        note("Mesh stopped")
    }

    // ------------------------------------------------------------ connections

    private fun startAdvertising() {
        val options = AdvertisingOptions.Builder().setStrategy(STRATEGY).build()
        client.startAdvertising(myName, SERVICE_ID, lifecycle, options)
            .addOnFailureListener { note("Advertising failed: ${it.message}") }
    }

    private fun startDiscovery() {
        val options = DiscoveryOptions.Builder().setStrategy(STRATEGY).build()
        client.startDiscovery(SERVICE_ID, discovery, options)
            .addOnFailureListener { note("Discovery failed: ${it.message}") }
    }

    private val discovery = object : EndpointDiscoveryCallback() {
        override fun onEndpointFound(endpointId: String, info: DiscoveredEndpointInfo) {
            if (info.serviceId != SERVICE_ID || connected.containsKey(endpointId)) return
            val (peer, position) = ChainRules.parse(info.endpointName)
            if (peer == repo.deviceId) return // our own advertisement (seen on emulators): never connect to ourselves
            if (!ChainRules.allowed(myPosition, position)) {
                if (skipped.add(endpointId)) note("Skipping $peer (chain mode: not my neighbour)")
                return
            }
            if (!requested.add(endpointId)) return
            note("Found $peer, connecting…")
            client.requestConnection(myName, endpointId, lifecycle)
                .addOnFailureListener { requested.remove(endpointId) } // usually: they connected to us first
        }

        override fun onEndpointLost(endpointId: String) {
            requested.remove(endpointId)
        }
    }

    private val lifecycle = object : ConnectionLifecycleCallback() {
        override fun onConnectionInitiated(endpointId: String, info: ConnectionInfo) {
            // Emergency mesh: accept everyone (except non-neighbours in demo chain mode).
            // Nearby encrypts the link; message signatures (not the link) are what make
            // content trustworthy.
            val (peer, position) = ChainRules.parse(info.endpointName)
            if (peer == repo.deviceId || !ChainRules.allowed(myPosition, position)) {
                client.rejectConnection(endpointId)
                return
            }
            names[endpointId] = peer
            client.acceptConnection(endpointId, payloads)
        }

        override fun onConnectionResult(endpointId: String, result: ConnectionResolution) {
            val name = names.remove(endpointId) ?: endpointId
            requested.remove(endpointId)
            if (!result.status.isSuccess) return
            connected[endpointId] = name
            publishPeers()
            note("Connected to $name")
            scope.launch { send(endpointId, repo.inventory()) }
        }

        override fun onDisconnected(endpointId: String) {
            connected.remove(endpointId)?.let { note("Lost $it") }
            publishPeers()
        }
    }

    // ------------------------------------------------------------ payloads

    private val payloads = object : PayloadCallback() {
        override fun onPayloadReceived(endpointId: String, payload: Payload) {
            val bytes = payload.asBytes() ?: return
            val frame = FrameCodec.decode(bytes) ?: return
            val peer = connected[endpointId] ?: endpointId
            scope.launch { handle(endpointId, peer, frame) }
        }

        override fun onPayloadTransferUpdate(endpointId: String, update: PayloadTransferUpdate) = Unit
    }

    private suspend fun handle(endpointId: String, peer: String, frame: Frame) {
        when (frame) {
            is Frame.Inventory -> repo.framesFor(frame).forEach { send(endpointId, it) }
            is Frame.Msg -> repo.receiveMessage(frame.m, peer)?.let {
                val what = if (it.type == "SOS") "${Urgency.label(it.urgency)} SOS" else "status update"
                note("Got $what from $peer (hop ${it.hopCount}), passing it on")
            }
            is Frame.AckMsg -> if (repo.receiveAck(frame.a, peer)) note("Got ACK \"${frame.a.message.take(40)}\" from $peer")
            is Frame.Receipt -> repo.receiveReceipt(frame.delivered, peer)
        }
    }

    private fun push(frame: Frame, exceptPeer: String?) {
        val targets = connected.filterValues { it != exceptPeer }.keys.toList()
        if (targets.isNotEmpty()) client.sendPayload(targets, Payload.fromBytes(FrameCodec.encode(frame)))
    }

    private fun send(endpointId: String, frame: Frame) {
        client.sendPayload(endpointId, Payload.fromBytes(FrameCodec.encode(frame)))
            .addOnFailureListener { Log.w(TAG, "send to $endpointId failed", it) }
    }

    private fun publishPeers() {
        _peers.value = connected.values.sorted()
    }

    private fun note(text: String) {
        Log.i(TAG, text)
        val time = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        _log.value = (listOf("$time  $text") + _log.value).take(50)
    }

    companion object {
        const val SERVICE_ID = "com.crisisnet.mesh"
        private val STRATEGY = Strategy.P2P_CLUSTER
        private const val TAG = "CrisisNetMesh"
    }
}
