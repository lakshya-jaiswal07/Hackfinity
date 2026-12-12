package com.crisisnet.app.mesh

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.crisisnet.app.CrisisNetApp
import com.crisisnet.app.notify.Notifications
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

/**
 * Keeps the mesh running while the screen is off: a foreground service with a
 * permanent "CrisisNet mesh active" notification (Android requires one).
 */
class MeshService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    override fun onCreate() {
        super.onCreate()
        val app = application as CrisisNetApp
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE else 0
        ServiceCompat.startForeground(this, Notifications.MESH_ID, Notifications.mesh(this, 0, 0), type)
        app.mesh.start()
        scope.launch {
            combine(app.mesh.peers, app.repo.observe()) { peers, msgs -> peers.size to msgs.count { it.kind != "ACK" } }
                .collect { (peers, carrying) -> Notifications.updateMesh(this@MeshService, peers, carrying) }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int) = START_STICKY

    override fun onDestroy() {
        (application as CrisisNetApp).mesh.stop()
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        fun start(context: Context) =
            ContextCompat.startForegroundService(context, Intent(context, MeshService::class.java))

        fun stop(context: Context) = context.stopService(Intent(context, MeshService::class.java))
    }
}
