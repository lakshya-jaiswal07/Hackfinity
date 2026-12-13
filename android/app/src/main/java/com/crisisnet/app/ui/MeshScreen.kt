package com.crisisnet.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.ui.res.stringResource
import com.crisisnet.app.R
import com.crisisnet.app.data.StoredMessage

@Composable
fun MeshScreen(vm: MainViewModel, modifier: Modifier) {
    val messages by vm.messages.collectAsStateWithLifecycle()
    val peers by vm.peers.collectAsStateWithLifecycle()
    val running by vm.meshRunning.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val chainPosition by vm.chainPosition.collectAsStateWithLifecycle()
    val lastSync by vm.lastSync.collectAsStateWithLifecycle()
    val log by vm.meshLog.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()

    val live = remember(messages, now) { messages.filter { it.expiresAt > now } }
    val carried = live.filter { it.kind != "ACK" }

    LazyColumn(modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Section(stringResource(R.string.this_phone), Modifier.padding(top = 14.dp)) {
                Text(vm.deviceId, style = androidx.compose.material3.MaterialTheme.typography.titleMedium, color = Palette.Fog)
                Text(
                    if (!running) stringResource(R.string.mesh_off)
                    else if (peers.isEmpty()) stringResource(R.string.looking_nearby)
                    else stringResource(R.string.connected_to, peers.joinToString(", ")),
                    color = if (peers.isEmpty()) Palette.Muted else Palette.Ok,
                )
                Text(stringResource(R.string.carrying, carried.size, carried.count { it.delivered }, live.count { it.kind == "ACK" }))
                if (chainPosition > 0) {
                    val neighbours = listOf(chainPosition - 1, chainPosition + 1).filter { it >= 1 }.joinToString(" & ")
                    Text(stringResource(R.string.chain_status, chainPosition, neighbours), color = Palette.High, fontSize = 13.sp)
                }
                Text(stringResource(R.string.tip_airplane), color = Palette.Muted, fontSize = 12.sp)
            }
        }
        item {
            Section(stringResource(R.string.share_title)) {
                Text(stringResource(R.string.share_body), fontSize = 13.sp)
                OutlinedButton(onClick = { vm.shareApp() }, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.share_button))
                }
            }
        }
        item {
            Section(stringResource(R.string.gateway_title)) {
                Text(
                    when {
                        relayOnly -> stringResource(R.string.gw_relay_only)
                        online -> stringResource(R.string.gw_online)
                        else -> stringResource(R.string.gw_offline)
                    },
                    color = if (online && !relayOnly) Palette.Info else Palette.Muted,
                )
                lastSync?.let { Text(stringResource(R.string.last_sync, it), fontSize = 13.sp) }
                Button(onClick = { vm.syncNow() }, enabled = online && !relayOnly, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.sync_now))
                }
            }
        }
        item { Section(stringResource(R.string.messages_on_phone, live.size)) {} }
        if (live.isEmpty()) item { Text(stringResource(R.string.nothing_yet), color = Palette.Muted) }
        items(live, key = { it.id }) { MessageRow(it, now) }
        item {
            Section(stringResource(R.string.mesh_activity)) {
                if (log.isEmpty()) Text(stringResource(R.string.no_activity), color = Palette.Muted)
                log.take(20).forEach { Text(it, fontFamily = FontFamily.Monospace, fontSize = 11.sp) }
            }
        }
        item { Text("", Modifier.padding(bottom = 8.dp)) }
    }
}

@Composable
private fun MessageRow(s: StoredMessage, now: Long) {
    val ack = s.ack()
    val msg = s.message()
    val edge = when { ack != null -> Palette.Ok; msg != null -> Palette.urgency(msg.urgency); else -> Palette.Rule }
    val type = androidx.compose.material3.MaterialTheme.typography
    Row(Modifier.fillMaxWidth().height(androidx.compose.foundation.layout.IntrinsicSize.Min)) {
        androidx.compose.foundation.layout.Box(Modifier.width(4.dp).fillMaxHeight().background(edge))
        Column(Modifier.padding(start = 12.dp, top = 2.dp, bottom = 2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                when {
                    ack != null -> stringResource(R.string.ack_from_cr)
                    s.isMine -> stringResource(R.string.created_here)
                    else -> stringResource(R.string.relayed_from, s.receivedFrom ?: stringResource(R.string.the_server))
                },
                style = type.labelMedium, color = Palette.Muted,
            )
            if (ack != null) {
                Text(ack.message, style = type.titleSmall, color = Palette.Fog)
                Text(stringResource(R.string.ack_meta, ack.responder, ack.ackFor.take(8), ago(ack.createdAt, now)), style = type.bodySmall, color = Palette.Muted)
                Text(stringResource(if (s.verified) R.string.sig_verified else R.string.unverified), style = type.bodySmall, color = if (s.verified) Palette.Ok else Palette.Muted)
            } else if (msg != null) {
                Text(
                    if (msg.type == "SOS") "${urgencyLabel(msg.urgency)}: ${needsText(msg.needs)}, ${people(msg.peopleCount)}" else stringResource(R.string.status_pill),
                    style = type.titleSmall, color = Palette.Fog,
                )
                msg.note?.let { Text("\u201C$it\u201D", style = type.bodyMedium, color = Palette.Fog) }
                if (msg.sealed != null) Text(stringResource(R.string.sealed_info), style = type.bodySmall, color = Palette.Muted)
                Text(stringResource(R.string.from_meta, msg.originDeviceId, msg.hopCount, ago(msg.createdAt, now)), style = type.bodySmall, color = Palette.Muted)
                Text(
                    stringResource(if (s.delivered) R.string.delivered_short else R.string.not_delivered),
                    style = type.labelMedium, color = if (s.delivered) Palette.Ok else Palette.High,
                )
            }
        }
    }
}
