package com.crisisnet.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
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
import com.crisisnet.app.data.StoredMessage
import com.crisisnet.app.model.Needs
import com.crisisnet.app.model.Urgency

@Composable
fun MeshScreen(vm: MainViewModel, modifier: Modifier) {
    val messages by vm.messages.collectAsStateWithLifecycle()
    val peers by vm.peers.collectAsStateWithLifecycle()
    val running by vm.meshRunning.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val lastSync by vm.lastSync.collectAsStateWithLifecycle()
    val log by vm.meshLog.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()

    val live = remember(messages, now) { messages.filter { it.expiresAt > now } }
    val carried = live.filter { it.kind != "ACK" }

    LazyColumn(modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Section("This phone", Modifier.padding(top = 16.dp)) {
                Text(vm.deviceId, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
                Text(
                    if (!running) "Mesh is off (turn it on in Settings)"
                    else if (peers.isEmpty()) "Looking for nearby phones…"
                    else "Connected to: ${peers.joinToString(", ")}",
                    color = if (peers.isEmpty()) Palette.Muted else Palette.Ok,
                )
                Text(
                    "Carrying ${carried.size} message(s) · ${carried.count { it.delivered }} delivered · " +
                        "${live.count { it.kind == "ACK" }} ACK(s)",
                )
                Text(
                    "Tip: in airplane mode, switch Bluetooth and Wi-Fi back on. Phones connect within ~50–100 m.",
                    color = Palette.Muted, fontSize = 12.sp,
                )
            }
        }
        item {
            Section("Gateway (internet upload)") {
                Text(
                    when {
                        relayOnly -> "Relay-only mode: this phone never uploads (demo setting)."
                        online -> "Internet available: this phone uploads everything it carries."
                        else -> "No internet: messages wait here until this or another phone gets online."
                    },
                    color = if (online && !relayOnly) Palette.Info else Palette.Muted,
                )
                lastSync?.let { Text("Last sync: $it", fontSize = 13.sp) }
                Button(onClick = { vm.syncNow() }, enabled = online && !relayOnly, modifier = Modifier.fillMaxWidth()) {
                    Text("Sync now")
                }
            }
        }
        item { Text("MESSAGES ON THIS PHONE (${live.size})", fontSize = 12.sp, color = Palette.Muted, fontWeight = FontWeight.SemiBold) }
        if (live.isEmpty()) item { Text("Nothing yet.", color = Palette.Muted) }
        items(live, key = { it.id }) { MessageRow(it, now) }
        item {
            Section("Mesh activity") {
                if (log.isEmpty()) Text("No activity yet.", color = Palette.Muted)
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
    Section(
        when {
            ack != null -> "ACK from the control room"
            s.isMine -> "Created on this phone"
            else -> "Relayed from ${s.receivedFrom ?: "the server"}"
        }
    ) {
        if (ack != null) {
            Text(ack.message, fontWeight = FontWeight.SemiBold)
            Text("${ack.responder} · for SOS ${ack.ackFor.take(8)}… · ${ago(ack.createdAt, now)}", color = Palette.Muted, fontSize = 12.sp)
            Text(if (s.verified) "✓ Signature verified" else "Unverified", color = if (s.verified) Palette.Ok else Palette.Muted, fontSize = 12.sp)
        } else if (msg != null) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Pill(if (msg.type == "SOS") Urgency.label(msg.urgency).uppercase() else "STATUS", Palette.urgency(msg.urgency), filled = true)
                Text(if (s.delivered) "✓ Delivered" else "⏳ Not delivered yet", color = if (s.delivered) Palette.Ok else Palette.High, fontSize = 13.sp)
            }
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                if (msg.type == "SOS") Text("${Needs.text(msg.needs)} · ${people(msg.peopleCount)}", fontWeight = FontWeight.SemiBold)
                msg.note?.let { Text("“$it”") }
                Text(
                    "from ${msg.originDeviceId} · ${msg.hopCount} hop(s) · ${ago(msg.createdAt, now)}",
                    color = Palette.Muted, fontSize = 12.sp,
                )
            }
        }
    }
}
