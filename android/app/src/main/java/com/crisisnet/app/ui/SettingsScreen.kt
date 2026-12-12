package com.crisisnet.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle

@Composable
fun SettingsScreen(vm: MainViewModel, modifier: Modifier) {
    val serverUrl by vm.serverUrl.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val running by vm.meshRunning.collectAsStateWithLifecycle()
    val serverKey by vm.serverKey.collectAsStateWithLifecycle()
    var url by remember(serverUrl) { mutableStateOf(serverUrl) }
    var confirmClear by remember { mutableStateOf(false) }

    Column(
        modifier.verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Section("Control room server") {
            OutlinedTextField(url, { url = it }, label = { Text("Server URL") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button(onClick = { vm.setServerUrl(url) }, enabled = url.startsWith("http")) { Text("Save") }
            Text("Emulator: http://10.0.2.2:8000 · Phone on the same Wi-Fi: http://<laptop-ip>:8000 · Deployed: https://…",
                color = Palette.Muted, fontSize = 12.sp)
        }

        Section("Mesh") {
            ToggleRow("Mesh active", "Find and relay messages for nearby phones", running) { vm.setMesh(it) }
            ToggleRow(
                "Relay-only mode",
                "For demos: act as if this phone has no internet. It only passes messages on and never uploads.",
                relayOnly,
            ) { vm.setRelayOnly(it) }
        }

        Section("Security") {
            Text("• Every SOS from this phone is signed with a key stored in the Android Keystore, so rescuers can see it was not altered on the way.")
            Text(
                if (serverKey != null) "• Control-room key saved ✓ Fake \"help is coming\" messages are rejected."
                else "• Control-room key not downloaded yet. It is fetched automatically the first time this phone is online.",
                color = if (serverKey != null) Palette.Ok else Palette.High,
            )
        }

        Section("Data") {
            OutlinedButton(onClick = { confirmClear = true }) { Text("Delete all messages on this phone") }
        }

        Section("How CrisisNet works") {
            Text("1. You send an SOS. It is saved on your phone and signed.")
            Text("2. Nearby phones running CrisisNet pick it up over Bluetooth / Wi-Fi and carry it, hop by hop (max 10).")
            Text("3. The first phone with internet uploads everything it carries to the control room.")
            Text("4. The control room's reply (ACK) travels back the same way, and your phone shows \"Help is coming\".")
        }
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Delete all messages?") },
            text = { Text("Messages this phone is carrying for other people will be lost if no one else has them.") },
            confirmButton = { TextButton(onClick = { vm.clearAll(); confirmClear = false }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun ToggleRow(title: String, subtitle: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title)
            Text(subtitle, color = Palette.Muted, fontSize = 12.sp)
        }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}
