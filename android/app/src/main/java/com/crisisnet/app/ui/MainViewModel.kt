package com.crisisnet.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.crisisnet.app.CrisisNetApp
import com.crisisnet.app.data.Fix
import com.crisisnet.app.data.SosDraft
import com.crisisnet.app.data.StoredMessage
import com.crisisnet.app.mesh.MeshService
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.sync.Gateway
import com.crisisnet.app.sync.SyncScheduler
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** Bridges the screens to the app's objects. Holds no business rules itself. */
class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as CrisisNetApp

    val deviceId = app.settings.deviceId
    val messages: StateFlow<List<StoredMessage>> =
        app.repo.observe().stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val peers = app.mesh.peers
    val meshRunning = app.mesh.running
    val meshLog = app.mesh.log
    val online = app.connectivity.online
    val relayOnly = app.settings.relayOnly
    val serverUrl = app.settings.serverUrl
    val serverKey = app.settings.serverKey
    val lastSync = app.settings.lastSync

    /** Ticks every 20 s so "5 min ago" labels stay fresh. */
    val now: StateFlow<Long> = flow { while (true) { emit(System.currentTimeMillis()); delay(20_000) } }
        .stateIn(viewModelScope, SharingStarted.Eagerly, System.currentTimeMillis())

    private val _fix = MutableStateFlow<Fix?>(null)
    val fix: StateFlow<Fix?> = _fix
    private val _locating = MutableStateFlow(false)
    val locating: StateFlow<Boolean> = _locating

    private val _events = MutableSharedFlow<String>(extraBufferCapacity = 8)
    /** One-off messages for the snackbar. */
    val events: SharedFlow<String> = _events

    fun onPermissionsGranted() {
        MeshService.start(app)
        refreshLocation()
    }

    fun refreshLocation() = viewModelScope.launch {
        _locating.value = true
        app.locator.current()?.let { _fix.value = it }
        _locating.value = false
        if (_fix.value == null) _events.emit("No GPS fix yet. Go near a window or outside and tap refresh.")
    }

    fun sendSos(draft: SosDraft) = viewModelScope.launch {
        val fix = _fix.value ?: return@launch _events.emit("Waiting for GPS…")
        app.repo.createSos(draft, fix)
        SyncScheduler.syncSoon(app)
        _events.emit("SOS saved. Sharing it with nearby phones…")
    }

    fun imSafe(sos: MeshMessage) = viewModelScope.launch {
        val fix = _fix.value ?: Fix(sos.lat, sos.lng, sos.accuracyM)
        app.repo.createStatus(sos.id, "I'm safe now", sos.peopleCount, fix)
        SyncScheduler.syncSoon(app)
        _events.emit("Update sent: you are safe")
    }

    fun syncNow() = viewModelScope.launch {
        _events.emit(
            when (val r = app.gateway.syncOnce()) {
                is Gateway.Result.Done -> "Uploaded ${r.uploaded} message(s) · ${r.newAcks} new ACK(s)"
                is Gateway.Result.Skipped -> "Not synced: ${r.why}"
                is Gateway.Result.Failed -> "Sync failed: ${r.error}"
            }
        )
    }

    fun setMesh(on: Boolean) = if (on) MeshService.start(app) else MeshService.stop(app)
    fun setRelayOnly(on: Boolean) = app.settings.setRelayOnly(on)
    fun setServerUrl(url: String) {
        app.settings.setServerUrl(url)
        viewModelScope.launch { _events.emit("Server saved") }
    }

    fun clearAll() = viewModelScope.launch {
        app.repo.clearAll()
        _events.emit("All messages deleted from this phone")
    }
}
