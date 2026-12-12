package com.crisisnet.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.crisisnet.app.data.SosDraft
import com.crisisnet.app.model.Needs
import com.crisisnet.app.model.Urgency

@Composable
fun SosScreen(vm: MainViewModel, modifier: Modifier) {
    val messages by vm.messages.collectAsStateWithLifecycle()
    val peers by vm.peers.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val fix by vm.fix.collectAsStateWithLifecycle()
    val locating by vm.locating.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()

    // My most recent SOS that is still alive, its ACKs, and whether I already said I'm safe.
    val mine = remember(messages, now) {
        messages.filter { it.isMine && it.kind == "SOS" && it.expiresAt > now }.maxByOrNull { it.createdAt }
    }
    val mySos = remember(mine) { mine?.message() }
    val acks = remember(messages, mine) { messages.filter { it.kind == "ACK" && it.ackFor == mine?.id } }
    val markedSafe = remember(messages, mine) {
        messages.any { it.isMine && it.kind == "STATUS" && it.message()?.refId == mine?.id }
    }

    Column(
        modifier.verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        StatusRow(peers.size, online, relayOnly)

        if (mine != null && mySos != null) {
            Section("Your SOS · ${ago(mySos.createdAt, now)}") {
                Text("${Urgency.label(mySos.urgency)} · ${Needs.text(mySos.needs)} · ${people(mySos.peopleCount)}", fontWeight = FontWeight.SemiBold)
                when {
                    mine.delivered -> Text("✓ Delivered to the rescue control room", color = Palette.Ok)
                    peers.isNotEmpty() -> Text("Passing it to ${peers.size} nearby phone(s)…", color = Palette.High)
                    else -> Text("Waiting for a nearby phone or internet. Keep the app open.", color = Palette.High)
                }
                acks.forEach { s ->
                    val a = s.ack() ?: return@forEach
                    Card(colors = CardDefaults.cardColors(containerColor = Color(0xFF0F2A17))) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("Help is coming", color = Palette.Ok, fontWeight = FontWeight.Bold, fontSize = 18.sp)
                            Text(a.message, fontSize = 16.sp)
                            Text("— ${a.responder} · ${ago(a.createdAt, now)}", color = Palette.Muted, fontSize = 12.sp)
                            Text(
                                if (s.verified) "✓ Signed by the control room" else "Not yet verified (control-room key not downloaded)",
                                color = if (s.verified) Palette.Ok else Palette.Muted, fontSize = 12.sp,
                            )
                        }
                    }
                }
                if (markedSafe) {
                    Text("You told rescuers you are safe.", color = Palette.Ok)
                } else {
                    OutlinedButton(onClick = { vm.imSafe(mySos) }, modifier = Modifier.fillMaxWidth()) { Text("I'm safe now") }
                }
            }
        }

        SosForm(
            locationText = when {
                fix != null -> "%.5f, %.5f · ±%d m".format(fix!!.lat, fix!!.lng, fix!!.accuracyM.toInt())
                locating -> "Getting GPS fix…"
                else -> "No GPS fix yet"
            },
            hasFix = fix != null,
            onRefreshLocation = { vm.refreshLocation() },
            onSend = vm::sendSos,
            again = mine != null,
        )

        Text(
            "Works without mobile network: your SOS hops from phone to phone over Bluetooth / Wi-Fi " +
                "until one phone has internet and delivers it.",
            color = Palette.Muted, fontSize = 13.sp,
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SosForm(
    locationText: String,
    hasFix: Boolean,
    onRefreshLocation: () -> Unit,
    onSend: (SosDraft) -> Unit,
    again: Boolean,
) {
    var urgency by rememberSaveable { mutableIntStateOf(Urgency.CRITICAL) }
    var needs by rememberSaveable { mutableStateOf(listOf<String>()) }
    var people by rememberSaveable { mutableIntStateOf(1) }
    var note by rememberSaveable { mutableStateOf("") }

    Section(if (again) "Send another SOS" else "Send an SOS") {
        Text("How urgent?")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(Urgency.CRITICAL, Urgency.HIGH, Urgency.MEDIUM).forEach { u ->
                val color = Palette.urgency(u)
                FilterChip(
                    selected = urgency == u,
                    onClick = { urgency = u },
                    label = { Text(Urgency.label(u)) },
                    colors = FilterChipDefaults.filterChipColors(selectedContainerColor = color, selectedLabelColor = Color.Black),
                )
            }
        }

        Text("What do you need?")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Needs.ALL.forEach { n ->
                FilterChip(
                    selected = n in needs,
                    onClick = { needs = if (n in needs) needs - n else needs + n },
                    label = { Text(Needs.label(n)) },
                )
            }
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("People with you", Modifier.weight(1f))
            OutlinedButton(onClick = { if (people > 1) people-- }) { Text("−") }
            Text("$people", Modifier.padding(horizontal = 16.dp), fontSize = 20.sp, fontWeight = FontWeight.Bold)
            OutlinedButton(onClick = { if (people < 99) people++ }) { Text("+") }
        }

        OutlinedTextField(
            value = note,
            onValueChange = { note = it.take(200) },
            label = { Text("Short note (optional)") },
            supportingText = { Text("${note.length} / 200") },
            modifier = Modifier.fillMaxWidth(),
        )

        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("📍 $locationText", Modifier.weight(1f), color = if (hasFix) Color.Unspecified else Palette.High)
            IconButton(onClick = onRefreshLocation) { Icon(Icons.Filled.Refresh, "Refresh location") }
        }

        Spacer(Modifier.height(4.dp))
        Button(
            onClick = {
                onSend(SosDraft(urgency, needs, people, note))
                note = ""
            },
            enabled = needs.isNotEmpty() && hasFix,
            modifier = Modifier.fillMaxWidth().height(64.dp),
            colors = ButtonDefaults.buttonColors(containerColor = Palette.Critical),
        ) { Text("SEND SOS", fontSize = 20.sp, fontWeight = FontWeight.Bold) }
        if (needs.isEmpty()) Text("Pick at least one need.", color = Palette.Muted, fontSize = 12.sp)
    }
}
