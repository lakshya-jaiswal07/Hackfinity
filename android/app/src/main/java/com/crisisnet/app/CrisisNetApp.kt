package com.crisisnet.app

import android.app.Application
import com.crisisnet.app.data.AppDatabase
import com.crisisnet.app.data.MeshRepository
import com.crisisnet.app.data.Settings
import com.crisisnet.app.location.Locator
import com.crisisnet.app.map.OfflineMaps
import com.crisisnet.app.mesh.MeshManager
import com.crisisnet.app.notify.Notifications
import com.crisisnet.app.security.DeviceKeys
import com.crisisnet.app.sync.Api
import com.crisisnet.app.sync.Connectivity
import com.crisisnet.app.sync.Gateway
import com.crisisnet.app.sync.SyncScheduler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import org.maplibre.android.MapLibre

/** Creates the app's few long-lived objects once and wires them together. */
class CrisisNetApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    lateinit var settings: Settings; private set
    lateinit var repo: MeshRepository; private set
    lateinit var mesh: MeshManager; private set
    lateinit var gateway: Gateway; private set
    lateinit var connectivity: Connectivity; private set
    lateinit var locator: Locator; private set
    lateinit var offlineMaps: OfflineMaps; private set

    override fun onCreate() {
        super.onCreate()
        settings = Settings(this)
        repo = MeshRepository(AppDatabase.create(this).messages(), settings, DeviceKeys())
        mesh = MeshManager(this, repo, scope) { settings.chainPosition.value }
        gateway = Gateway(repo, settings, Api { settings.serverUrl.value })
        connectivity = Connectivity(this)
        locator = Locator(this)
        MapLibre.getInstance(this) // map engine, before any map or offline area is used
        offlineMaps = OfflineMaps(this)

        Notifications.createChannels(this)
        SyncScheduler.schedulePeriodic(this)

        // "Help is coming" notification when an ACK for one of our SOS arrives (via mesh or server).
        scope.launch { repo.ackForMe.collect { Notifications.helpIsComing(this@CrisisNetApp, it) } }
        // Became a gateway (internet came back) or got something new to deliver -> sync.
        scope.launch {
            combine(connectivity.online, settings.relayOnly) { on, relay -> on && !relay }
                .collect { if (it) SyncScheduler.syncSoon(this@CrisisNetApp) }
        }
        scope.launch { repo.outbox.collect { if (connectivity.online.value) SyncScheduler.syncSoon(this@CrisisNetApp) } }
        // Drop expired messages now and then.
        scope.launch { while (true) { repo.purgeExpired(); delay(10 * 60_000L) } }
    }
}
