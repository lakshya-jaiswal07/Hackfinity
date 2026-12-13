package com.crisisnet.app.ui

import android.graphics.RectF
import android.text.format.Formatter
import android.view.Gravity
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.crisisnet.app.R
import com.crisisnet.app.data.Fix
import com.crisisnet.app.data.StoredMessage
import com.crisisnet.app.map.Geo
import com.crisisnet.app.map.OfflineMaps
import com.crisisnet.app.model.MeshMessage
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.expressions.Expression.color
import org.maplibre.android.style.expressions.Expression.eq
import org.maplibre.android.style.expressions.Expression.get
import org.maplibre.android.style.expressions.Expression.literal
import org.maplibre.android.style.expressions.Expression.match
import org.maplibre.android.style.expressions.Expression.stop
import org.maplibre.android.style.expressions.Expression.toNumber
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.PropertyFactory.circleColor
import org.maplibre.android.style.layers.PropertyFactory.circleOpacity
import org.maplibre.android.style.layers.PropertyFactory.circleRadius
import org.maplibre.android.style.layers.PropertyFactory.circleStrokeColor
import org.maplibre.android.style.layers.PropertyFactory.circleStrokeWidth
import org.maplibre.android.style.sources.GeoJsonSource
import org.maplibre.geojson.Feature
import org.maplibre.geojson.FeatureCollection
import org.maplibre.geojson.Point
import java.util.Locale

/** An SOS whose location this phone can read: its own, or a relayed one that isn't sealed. */
private data class MapPin(val stored: StoredMessage, val msg: MeshMessage) {
    val id get() = msg.id
}

private const val SOURCE = "crisisnet-pins"
private const val LAYER_PINS = "crisisnet-pins"
private const val LAYER_HALO = "crisisnet-halo"
private const val LAYER_SELECTED = "crisisnet-selected"
private val INDIA = LatLng(20.59, 78.96)

/**
 * Map tab: where you are, your SOS and every SOS this phone carries whose location it can
 * read, with distance and direction. Works offline for areas saved with "Save this area".
 */
@Composable
fun MapScreen(vm: MainViewModel, modifier: Modifier) {
    val messages by vm.messages.collectAsStateWithLifecycle()
    val fix by vm.fix.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()

    val live = remember(messages, now) { messages.filter { it.expiresAt > now && it.kind == "SOS" } }
    val pins = remember(live) {
        live.mapNotNull { s -> s.message()?.takeIf { it.sealed == null && (it.lat != 0.0 || it.lng != 0.0) }?.let { MapPin(s, it) } }
    }
    val locked = live.size - pins.size
    val acked = remember(messages) { messages.filter { it.kind == "ACK" }.mapNotNull { it.ackFor }.toSet() }

    var selectedId by rememberSaveable { mutableStateOf<String?>(null) }
    var map by remember { mutableStateOf<MapLibreMap?>(null) }
    var style by remember { mutableStateOf<Style?>(null) }
    var centered by rememberSaveable { mutableStateOf(false) }
    var showLockedHelp by remember { mutableStateOf(false) }

    val mapView = rememberMapView()
    LaunchedEffect(Unit) { vm.refreshMapAreas() }

    Box(modifier) {
        AndroidView(factory = { mapView }, modifier = Modifier.fillMaxSize())

        val density = LocalDensity.current
        LaunchedEffect(mapView) {
            mapView.getMapAsync { m ->
                with(m.uiSettings) {
                    isLogoEnabled = false
                    isRotateGesturesEnabled = false
                    attributionGravity = Gravity.TOP or Gravity.END
                    with(density) { setAttributionMargins(0, 68.dp.roundToPx(), 12.dp.roundToPx(), 0) }
                    setAttributionTintColor(Palette.Muted.toArgb())
                }
                m.addOnMapClickListener { point ->
                    val p = m.projection.toScreenLocation(point)
                    val r = with(density) { 24.dp.toPx() }
                    selectedId = m.queryRenderedFeatures(RectF(p.x - r, p.y - r, p.x + r, p.y + r), LAYER_PINS)
                        .firstOrNull { it.getStringProperty("kind") != "me" }?.getStringProperty("id")
                    true
                }
                m.setStyle(Style.Builder().fromUri(OfflineMaps.STYLE_URL)) { s ->
                    addPinLayers(s)
                    style = s
                }
                map = m
            }
        }

        // Keep the pins in step with the phone's messages and GPS.
        LaunchedEffect(style, pins, fix, selectedId) {
            val s = style ?: return@LaunchedEffect
            s.getSourceAs<GeoJsonSource>(SOURCE)?.setGeoJson(features(pins, fix))
            (s.getLayer(LAYER_SELECTED) as? CircleLayer)?.setFilter(eq(get("id"), literal(selectedId ?: "")))
        }
        // First view: on me, else on the first pin, else the whole country.
        LaunchedEffect(map, fix) {
            val m = map ?: return@LaunchedEffect
            if (centered) return@LaunchedEffect
            val f = fix
            when {
                f != null -> { m.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(f.lat, f.lng), 13.0)); centered = true }
                pins.isNotEmpty() -> m.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(pins[0].msg.lat, pins[0].msg.lng), 13.0))
                else -> m.moveCamera(CameraUpdateFactory.newLatLngZoom(INDIA, 4.0))
            }
        }

        Column(Modifier.align(Alignment.TopStart).padding(12.dp).widthIn(max = 280.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            MapChip(stringResource(R.string.map_sos_count, pins.size))
            if (locked > 0) MapChip(stringResource(R.string.map_locked_count, locked)) { showLockedHelp = !showLockedHelp }
            if (showLockedHelp) {
                Surface(color = Palette.Card.copy(alpha = 0.95f), shape = RoundedCornerShape(12.dp)) {
                    Text(stringResource(R.string.map_locked_help), Modifier.padding(10.dp), fontSize = 12.sp)
                }
            }
        }
        SmallFloatingActionButton(
            onClick = {
                vm.refreshLocation()
                fix?.let { map?.animateCamera(CameraUpdateFactory.newLatLngZoom(LatLng(it.lat, it.lng), 14.0)) }
            },
            modifier = Modifier.align(Alignment.TopEnd).padding(12.dp),
            containerColor = Palette.Card,
        ) { Icon(Icons.Filled.LocationOn, stringResource(R.string.map_center), tint = Palette.Info) }

        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(12.dp)) {
            val selected = pins.firstOrNull { it.id == selectedId }
            if (selected != null) {
                PinCard(selected, fix, now, helpComing = selected.id in acked) { selectedId = null }
            } else {
                OfflineCard(vm) {
                    // save exactly what is on screen, named after its centre
                    map?.projection?.visibleRegion?.latLngBounds?.let { b ->
                        vm.saveMapArea(b, String.format(Locale.US, "%.2f°, %.2f°", b.center.latitude, b.center.longitude))
                    }
                }
            }
        }
    }
}

/** A MapView that follows the screen's lifecycle and is destroyed when the tab closes. */
@Composable
private fun rememberMapView(): MapView {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val mapView = remember { MapView(context).apply { onCreate(null) } }
    DisposableEffect(lifecycle, mapView) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> mapView.onStart()
                Lifecycle.Event.ON_RESUME -> mapView.onResume()
                Lifecycle.Event.ON_PAUSE -> mapView.onPause()
                Lifecycle.Event.ON_STOP -> mapView.onStop()
                else -> {}
            }
        }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) mapView.onPause()
            if (lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) mapView.onStop()
            mapView.onDestroy()
        }
    }
    return mapView
}

private val urgencyColor: Expression = match(
    toNumber(get("urgency")), color(Palette.Info.toArgb()),
    stop(0, color(Palette.Critical.toArgb())), stop(1, color(Palette.High.toArgb())), stop(2, color(Palette.Medium.toArgb())),
)

private fun addPinLayers(style: Style) {
    style.addSource(GeoJsonSource(SOURCE))
    // soft ring under your own SOS, so it stands out
    style.addLayer(CircleLayer(LAYER_HALO, SOURCE).withFilter(eq(get("kind"), literal("mine"))).withProperties(
        circleRadius(20f), circleColor(urgencyColor), circleOpacity(0.25f),
    ))
    style.addLayer(CircleLayer(LAYER_PINS, SOURCE).withProperties(
        circleRadius(match(get("kind"), literal(8f), stop("me", 7f), stop("mine", 11f))),
        circleColor(match(get("kind"), urgencyColor, stop("me", color(Palette.Info.toArgb())))),
        circleStrokeWidth(2f),
        circleStrokeColor(color(Color.White.toArgb())),
    ))
    style.addLayer(CircleLayer(LAYER_SELECTED, SOURCE).withFilter(eq(get("id"), literal(""))).withProperties(
        circleRadius(16f), circleOpacity(0f), circleStrokeWidth(3f), circleStrokeColor(color(Color.White.toArgb())),
    ))
}

private fun features(pins: List<MapPin>, fix: Fix?): FeatureCollection {
    val list = pins.map { p ->
        Feature.fromGeometry(Point.fromLngLat(p.msg.lng, p.msg.lat)).apply {
            addStringProperty("id", p.id)
            addStringProperty("kind", if (p.stored.isMine) "mine" else "other")
            addNumberProperty("urgency", p.msg.urgency ?: 9)
        }
    }.toMutableList()
    fix?.let {
        list += Feature.fromGeometry(Point.fromLngLat(it.lng, it.lat)).apply {
            addStringProperty("id", "me")
            addStringProperty("kind", "me")
        }
    }
    return FeatureCollection.fromFeatures(list)
}

@Composable
private fun MapChip(text: String, onClick: (() -> Unit)? = null) {
    Surface(
        color = Palette.Card.copy(alpha = 0.92f),
        shape = RoundedCornerShape(50),
        modifier = if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier,
    ) {
        Text(text, Modifier.padding(horizontal = 12.dp, vertical = 6.dp), fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun PinCard(pin: MapPin, fix: Fix?, now: Long, helpComing: Boolean, onClose: () -> Unit) {
    val m = pin.msg
    val compass = stringArrayResource(R.array.compass)
    Card(colors = CardDefaults.cardColors(containerColor = Palette.Card)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Pill(urgencyLabel(m.urgency), Palette.urgency(m.urgency), filled = true)
                Text(
                    if (pin.stored.isMine) stringResource(R.string.map_your_sos) else stringResource(R.string.map_sos_from, m.originDeviceId),
                    Modifier.weight(1f), fontWeight = FontWeight.SemiBold, maxLines = 1,
                )
                IconButton(onClick = onClose) { Icon(Icons.Filled.Close, stringResource(R.string.cancel)) }
            }
            Text("${needsText(m.needs)}, ${people(m.peopleCount)}", style = androidx.compose.material3.MaterialTheme.typography.titleSmall)
            m.note?.let { Text("“$it”") }
            if (fix != null) {
                val d = Geo.distanceMeters(fix.lat, fix.lng, m.lat, m.lng)
                val where = if (d < 25) {
                    stringResource(R.string.map_here)
                } else {
                    val dist = if (d < 1000) stringResource(R.string.dist_m, d.toInt()) else stringResource(R.string.dist_km, d / 1000)
                    val dir = compass[Geo.compassIndex(Geo.bearingDegrees(fix.lat, fix.lng, m.lat, m.lng))]
                    stringResource(R.string.map_away, dist, dir)
                }
                Text(where, color = Palette.Info, fontWeight = FontWeight.SemiBold)
            } else {
                Text(stringResource(R.string.map_no_gps), color = Palette.Muted, fontSize = 12.sp)
            }
            Text(stringResource(R.string.from_meta, m.originDeviceId, m.hopCount, ago(m.createdAt, now)), color = Palette.Muted, fontSize = 12.sp)
            if (pin.stored.isMine) {
                when {
                    helpComing -> Text(stringResource(R.string.help_coming), color = Palette.Ok, fontWeight = FontWeight.Bold)
                    pin.stored.delivered -> Text(stringResource(R.string.delivered_short), color = Palette.Ok)
                    else -> Text(stringResource(R.string.not_delivered), color = Palette.High)
                }
            }
        }
    }
}

@Composable
private fun OfflineCard(vm: MainViewModel, onSave: () -> Unit) {
    val context = LocalContext.current
    val areas by vm.mapAreas.collectAsStateWithLifecycle()
    val progress by vm.mapProgress.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()
    var expanded by rememberSaveable { mutableStateOf(false) }
    val size = { b: Long -> Formatter.formatShortFileSize(context, b) }
    val open = expanded || areas.isEmpty()

    Card(colors = CardDefaults.cardColors(containerColor = Palette.Card.copy(alpha = 0.97f))) {
        Column(
            Modifier.padding(14.dp).heightIn(max = 320.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.offline_title), style = androidx.compose.material3.MaterialTheme.typography.titleSmall, color = Palette.Fog)
                Spacer(Modifier.weight(1f))
                if (areas.isNotEmpty()) {
                    TextButton(onClick = { expanded = !expanded }) {
                        Text(stringResource(if (expanded) R.string.offline_hide else R.string.offline_manage))
                    }
                }
            }
            val p = progress
            when {
                p != null -> {
                    LinearProgressIndicator(progress = { p.percent / 100f }, modifier = Modifier.fillMaxWidth())
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(stringResource(R.string.offline_saving, p.percent, size(p.bytes)), Modifier.weight(1f), fontSize = 13.sp)
                        TextButton(onClick = { vm.cancelMapSave() }) { Text(stringResource(R.string.cancel)) }
                    }
                }
                areas.isEmpty() -> Text(stringResource(R.string.offline_none), fontSize = 13.sp)
                else -> Text(
                    pluralStringResource(R.plurals.offline_areas, areas.size, areas.size, size(areas.sumOf { it.bytes })),
                    color = Palette.Ok, fontSize = 13.sp,
                )
            }
            if (open) {
                areas.forEach { a ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(stringResource(R.string.offline_area, a.name), fontSize = 14.sp)
                            Text(
                                if (a.complete) stringResource(R.string.offline_area_meta, size(a.bytes), ago(a.savedAt, now))
                                else stringResource(R.string.offline_incomplete, a.percent),
                                color = if (a.complete) Palette.Muted else Palette.High, fontSize = 12.sp,
                            )
                        }
                        if (!a.complete && progress == null && online) {
                            TextButton(onClick = { vm.resumeMapArea(a.id) }) { Text(stringResource(R.string.offline_continue)) }
                        }
                        IconButton(onClick = { vm.deleteMapArea(a.id) }) {
                            Icon(Icons.Filled.Delete, stringResource(R.string.delete), tint = Palette.Muted)
                        }
                    }
                }
                if (progress == null) {
                    Button(
                        onClick = onSave,
                        enabled = online,
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text(stringResource(R.string.offline_save)) }
                    Text(
                        stringResource(if (online) R.string.offline_save_hint else R.string.offline_need_net),
                        color = Palette.Muted, fontSize = 12.sp,
                    )
                }
            }
        }
    }
}
