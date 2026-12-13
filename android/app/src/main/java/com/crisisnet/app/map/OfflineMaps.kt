package com.crisisnet.app.map

import android.content.Context
import org.json.JSONObject
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.offline.OfflineManager
import org.maplibre.android.offline.OfflineRegion
import org.maplibre.android.offline.OfflineRegionError
import org.maplibre.android.offline.OfflineRegionStatus
import org.maplibre.android.offline.OfflineTilePyramidRegionDefinition

/**
 * Map areas saved on the phone, so the map still works when the internet is gone.
 *
 * The map is OpenFreeMap's vector tiles (free, no API key, OpenStreetMap data). Vector tiles
 * are small: a 20 km × 20 km area is a few MB. Saved areas live in MapLibre's own database;
 * besides them, places the user has already looked at stay cached (MapLibre's ambient cache).
 * All MapLibre callbacks arrive on the main thread.
 */
class OfflineMaps(private val context: Context, private val clock: () -> Long = System::currentTimeMillis) {

    data class Area(
        val id: Long,
        val name: String,
        val savedAt: Long,
        val bytes: Long,
        val percent: Int,
        val complete: Boolean,
    )

    /** A download in progress. */
    data class Progress(val percent: Int, val bytes: Long)

    sealed interface Event {
        data object Saved : Event
        data object TooBig : Event
        data class Failed(val reason: String) : Event
        data object Deleted : Event
    }

    private val manager by lazy { OfflineManager.getInstance(context) }
    private val regions = mutableMapOf<Long, OfflineRegion>()
    private var active: OfflineRegion? = null

    private val _areas = MutableStateFlow<List<Area>>(emptyList())
    val areas: StateFlow<List<Area>> = _areas
    private val _progress = MutableStateFlow<Progress?>(null)
    val progress: StateFlow<Progress?> = _progress
    private val _events = MutableSharedFlow<Event>(extraBufferCapacity = 8)
    val events: SharedFlow<Event> = _events

    /** Reload the list of saved areas (and their sizes). */
    fun refresh() {
        manager.listOfflineRegions(object : OfflineManager.ListOfflineRegionsCallback {
            override fun onList(offlineRegions: Array<OfflineRegion>?) {
                regions.clear()
                val list = offlineRegions.orEmpty()
                list.forEach { regions[it.id] = it }
                _areas.value = list.map { base(it) }
                list.forEach { r ->
                    r.getStatus(object : OfflineRegion.OfflineRegionStatusCallback {
                        override fun onStatus(status: OfflineRegionStatus?) {
                            if (status != null) update(r.id) { it.copy(bytes = status.completedResourceSize, percent = percent(status), complete = status.isComplete) }
                        }
                        override fun onError(error: String?) {}
                    })
                }
            }
            override fun onError(error: String) { _events.tryEmit(Event.Failed(error)) }
        })
    }

    /** Download every map tile inside [bounds] (zoom 0 to 14; closer zooms reuse the zoom-14 tiles). */
    fun save(bounds: LatLngBounds, name: String) {
        if (active != null) return
        if (bounds.latitudeSpan > MAX_SPAN_DEG || bounds.longitudeSpan > MAX_SPAN_DEG) {
            _events.tryEmit(Event.TooBig)
            return
        }
        val definition = OfflineTilePyramidRegionDefinition(
            STYLE_URL, bounds, 0.0, MAX_ZOOM, context.resources.displayMetrics.density,
        )
        val meta = JSONObject().put("name", name).put("saved_at", clock()).toString().toByteArray()
        _progress.value = Progress(0, 0)
        manager.createOfflineRegion(definition, meta, object : OfflineManager.CreateOfflineRegionCallback {
            override fun onCreate(offlineRegion: OfflineRegion) {
                regions[offlineRegion.id] = offlineRegion
                _areas.value = _areas.value + base(offlineRegion)
                start(offlineRegion)
            }
            override fun onError(error: String) {
                _progress.value = null
                _events.tryEmit(Event.Failed(error))
            }
        })
    }

    /** Continue an area whose download was interrupted (app closed, internet lost). */
    fun resume(id: Long) {
        if (active == null) regions[id]?.let { _progress.value = Progress(0, 0); start(it) }
    }

    fun cancel() {
        val r = active ?: return
        r.setObserver(null)
        r.setDownloadState(OfflineRegion.STATE_INACTIVE)
        active = null
        _progress.value = null
        delete(r.id, quiet = true)
    }

    fun delete(id: Long, quiet: Boolean = false) {
        val r = regions[id] ?: return
        if (r == active) { r.setObserver(null); r.setDownloadState(OfflineRegion.STATE_INACTIVE); active = null; _progress.value = null }
        r.delete(object : OfflineRegion.OfflineRegionDeleteCallback {
            override fun onDelete() {
                regions.remove(id)
                _areas.value = _areas.value.filter { it.id != id }
                if (!quiet) _events.tryEmit(Event.Deleted)
            }
            override fun onError(error: String) { _events.tryEmit(Event.Failed(error)) }
        })
    }

    private fun start(region: OfflineRegion) {
        active = region
        region.setObserver(object : OfflineRegion.OfflineRegionObserver {
            override fun onStatusChanged(status: OfflineRegionStatus) {
                val pct = percent(status)
                _progress.value = Progress(pct, status.completedResourceSize)
                update(region.id) { it.copy(bytes = status.completedResourceSize, percent = pct, complete = status.isComplete) }
                if (status.isComplete) {
                    region.setDownloadState(OfflineRegion.STATE_INACTIVE)
                    region.setObserver(null)
                    active = null
                    _progress.value = null
                    _events.tryEmit(Event.Saved)
                }
            }
            // Network hiccups are retried by MapLibre itself; only report them.
            override fun onError(error: OfflineRegionError) { _events.tryEmit(Event.Failed(error.message)) }
            override fun mapboxTileCountLimitExceeded(limit: Long) {
                cancel()
                _events.tryEmit(Event.TooBig)
            }
        })
        region.setDownloadState(OfflineRegion.STATE_ACTIVE)
    }

    private fun update(id: Long, change: (Area) -> Area) {
        _areas.value = _areas.value.map { if (it.id == id) change(it) else it }
    }

    private fun base(r: OfflineRegion): Area {
        val meta = runCatching { JSONObject(String(r.metadata)) }.getOrNull()
        return Area(
            id = r.id,
            name = meta?.optString("name").orEmpty(),
            savedAt = meta?.optLong("saved_at") ?: 0L,
            bytes = 0, percent = 0, complete = false,
        )
    }

    private fun percent(s: OfflineRegionStatus): Int =
        if (s.requiredResourceCount > 0) (100 * s.completedResourceCount / s.requiredResourceCount).toInt().coerceIn(0, 100) else 0

    companion object {
        /** Dark style, to match the app. OpenFreeMap: free, no key, OpenStreetMap data. */
        const val STYLE_URL = "https://tiles.openfreemap.org/styles/dark"
        const val MAX_ZOOM = 14.0
        /** About 40 km across: keeps a saved area to a few tens of MB at most. */
        const val MAX_SPAN_DEG = 0.4
    }
}
