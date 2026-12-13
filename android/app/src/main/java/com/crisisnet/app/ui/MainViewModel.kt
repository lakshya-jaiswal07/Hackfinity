package com.crisisnet.app.ui

import android.app.Application
import android.app.LocaleManager
import android.os.Build
import android.os.LocaleList
import androidx.annotation.StringRes
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.crisisnet.app.CrisisNetApp
import com.crisisnet.app.R
import com.crisisnet.app.data.Fix
import com.crisisnet.app.data.SosDraft
import com.crisisnet.app.data.StoredMessage
import com.crisisnet.app.map.OfflineMaps
import com.crisisnet.app.mesh.MeshService
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.sync.Gateway
import com.crisisnet.app.sync.SmsFallback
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
import org.maplibre.android.geometry.LatLngBounds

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
    val chainPosition = app.settings.chainPosition
    val serverUrl = app.settings.serverUrl
    val serverKey = app.settings.serverKey
    val serverEncKey = app.settings.serverEncKey
    val smsNumber = app.settings.smsNumber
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

    private fun say(@StringRes id: Int, vararg args: Any) = _events.tryEmit(app.getString(id, *args))

    // ---- offline map areas (Map tab)
    val mapAreas = app.offlineMaps.areas
    val mapProgress = app.offlineMaps.progress

    init {
        viewModelScope.launch {
            app.offlineMaps.events.collect {
                when (it) {
                    OfflineMaps.Event.Saved -> say(R.string.ev_map_saved)
                    OfflineMaps.Event.TooBig -> say(R.string.ev_map_too_big)
                    OfflineMaps.Event.Deleted -> say(R.string.ev_map_deleted)
                    is OfflineMaps.Event.Failed -> say(R.string.ev_map_failed, it.reason)
                }
            }
        }
    }

    fun refreshMapAreas() = app.offlineMaps.refresh()
    fun saveMapArea(bounds: LatLngBounds, name: String) = app.offlineMaps.save(bounds, name)
    fun resumeMapArea(id: Long) = app.offlineMaps.resume(id)
    fun cancelMapSave() = app.offlineMaps.cancel()
    fun deleteMapArea(id: Long) = app.offlineMaps.delete(id)

    fun onPermissionsGranted() {
        MeshService.start(app)
        refreshLocation()
    }

    fun refreshLocation() = viewModelScope.launch {
        _locating.value = true
        app.locator.current()?.let { _fix.value = it }
        _locating.value = false
        if (_fix.value == null) say(R.string.ev_no_gps)
    }

    fun sendSos(draft: SosDraft) = viewModelScope.launch {
        val fix = _fix.value ?: return@launch run { say(R.string.ev_wait_gps) }
        val sos = app.repo.createSos(draft, fix)
        SyncScheduler.syncSoon(app)
        say(R.string.ev_sos_saved)
        // No data connection: if a plain text message can still get out, send it that way too.
        val number = smsNumber.value
        if (!online.value && number.isNotBlank() && SmsFallback.canSendDirectly(app)) sendSms(number, sos)
    }

    /** "Also send by SMS" button: in the background if allowed, else via the SMS app. */
    fun sendBySms(sos: MeshMessage) {
        val number = smsNumber.value.ifBlank { return }
        if (SmsFallback.canSendDirectly(app)) sendSms(number, sos) else SmsFallback.compose(app, number, sos)
    }

    private fun sendSms(number: String, sos: MeshMessage) =
        runCatching { SmsFallback.send(app, number, sos) }
            .onSuccess { say(R.string.ev_sms_sent) }
            .onFailure { say(R.string.ev_sms_failed, it.message ?: it.javaClass.simpleName) }

    fun imSafe(sos: MeshMessage) = viewModelScope.launch {
        val fix = _fix.value ?: Fix(sos.lat, sos.lng, sos.accuracyM)
        app.repo.createStatus(sos.id, "I'm safe now", sos.peopleCount, fix)
        SyncScheduler.syncSoon(app)
        say(R.string.ev_safe_sent)
    }

    fun syncNow() = viewModelScope.launch {
        when (val r = app.gateway.syncOnce()) {
            is Gateway.Result.Done -> say(R.string.ev_uploaded, r.uploaded, r.newAcks)
            is Gateway.Result.Skipped -> say(R.string.ev_not_synced, r.why)
            is Gateway.Result.Failed -> say(R.string.ev_sync_failed, r.error)
        }
    }

    fun setMesh(on: Boolean) = if (on) MeshService.start(app) else MeshService.stop(app)
    fun setRelayOnly(on: Boolean) = app.settings.setRelayOnly(on)
    /** Demo chain position (0 = off). The mesh restarts so neighbours see the new position. */
    fun setChainPosition(position: Int) {
        if (position == app.settings.chainPosition.value) return
        app.settings.setChainPosition(position)
        app.mesh.restart()
    }
    fun setServerUrl(url: String) {
        app.settings.setServerUrl(url)
        say(R.string.ev_server_saved)
    }

    fun setSmsNumber(number: String) {
        app.settings.setSmsNumber(number)
        say(R.string.ev_sms_saved)
    }

    fun shareApp() = viewModelScope.launch {
        runCatching { ShareApp.share(app) }.onFailure { say(R.string.ev_share_failed, it.message ?: "") }
    }

    /** Per-app language (Android 13+). "" = follow the phone. */
    val canPickLanguage = Build.VERSION.SDK_INT >= 33
    fun language(): String =
        if (Build.VERSION.SDK_INT >= 33) app.getSystemService(LocaleManager::class.java).applicationLocales.toLanguageTags() else ""
    fun setLanguage(tag: String) {
        if (Build.VERSION.SDK_INT >= 33) {
            app.getSystemService(LocaleManager::class.java).applicationLocales = LocaleList.forLanguageTags(tag)
        }
    }

    fun clearAll() = viewModelScope.launch {
        app.repo.clearAll()
        say(R.string.ev_deleted)
    }
}
