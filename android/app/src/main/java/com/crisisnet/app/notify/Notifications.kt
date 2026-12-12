package com.crisisnet.app.notify

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.crisisnet.app.MainActivity
import com.crisisnet.app.R
import com.crisisnet.app.model.Ack

object Notifications {
    const val MESH_ID = 1
    private const val CH_MESH = "mesh"
    private const val CH_ALERTS = "alerts"

    fun createChannels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_MESH, context.getString(R.string.ch_mesh), NotificationManager.IMPORTANCE_LOW))
        nm.createNotificationChannel(NotificationChannel(CH_ALERTS, context.getString(R.string.ch_alerts), NotificationManager.IMPORTANCE_HIGH))
    }

    private fun openApp(context: Context) = PendingIntent.getActivity(
        context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE,
    )

    fun mesh(context: Context, peers: Int, carrying: Int): Notification =
        NotificationCompat.Builder(context, CH_MESH)
            .setSmallIcon(R.drawable.ic_stat_mesh)
            .setContentTitle(context.getString(R.string.notif_mesh_title))
            .setContentText(
                if (peers == 0) context.getString(R.string.notif_looking, carrying)
                else context.getString(R.string.notif_peers, peers, carrying)
            )
            .setOngoing(true)
            .setContentIntent(openApp(context))
            .build()

    fun updateMesh(context: Context, peers: Int, carrying: Int) = post(context, MESH_ID, mesh(context, peers, carrying))

    /** The moment that matters: the control room answered this phone's SOS. */
    fun helpIsComing(context: Context, ack: Ack) = post(
        context, ack.id.hashCode(),
        NotificationCompat.Builder(context, CH_ALERTS)
            .setSmallIcon(R.drawable.ic_stat_mesh)
            .setContentTitle(context.getString(R.string.help_coming))
            .setContentText("${ack.responder}: ${ack.message}")
            .setStyle(NotificationCompat.BigTextStyle().bigText("${ack.responder}: ${ack.message}"))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(openApp(context))
            .build(),
    )

    private fun post(context: Context, id: Int, n: Notification) {
        val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED || android.os.Build.VERSION.SDK_INT < 33
        if (allowed) NotificationManagerCompat.from(context).notify(id, n)
    }
}
