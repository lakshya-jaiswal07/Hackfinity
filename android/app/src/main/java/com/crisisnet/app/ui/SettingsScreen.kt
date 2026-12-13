package com.crisisnet.app.ui

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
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
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.crisisnet.app.R
import com.crisisnet.app.mesh.ChainRules

@Composable
fun SettingsScreen(vm: MainViewModel, modifier: Modifier) {
    val serverUrl by vm.serverUrl.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val chainPosition by vm.chainPosition.collectAsStateWithLifecycle()
    val running by vm.meshRunning.collectAsStateWithLifecycle()
    val serverKey by vm.serverKey.collectAsStateWithLifecycle()
    val serverEncKey by vm.serverEncKey.collectAsStateWithLifecycle()
    val smsNumber by vm.smsNumber.collectAsStateWithLifecycle()
    var url by remember(serverUrl) { mutableStateOf(serverUrl) }
    var sms by remember(smsNumber) { mutableStateOf(smsNumber) }
    var confirmClear by remember { mutableStateOf(false) }
    var language by remember { mutableStateOf(vm.language()) }
    // Sending in the background needs SEND_SMS; without it the SOS screen opens the SMS app instead.
    val smsPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}

    Column(
        modifier.verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (vm.canPickLanguage) {
            Section(stringResource(R.string.language)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("" to stringResource(R.string.language_system), "en" to "English", "hi" to "हिन्दी").forEach { (tag, label) ->
                        FilterChip(
                            selected = language == tag,
                            onClick = { language = tag; vm.setLanguage(tag) },
                            label = { Text(label) },
                        )
                    }
                }
            }
        }

        Section(stringResource(R.string.cr_server)) {
            OutlinedTextField(url, { url = it }, label = { Text(stringResource(R.string.server_url)) }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button(onClick = { vm.setServerUrl(url) }, enabled = url.startsWith("http")) { Text(stringResource(R.string.save)) }
            Text(stringResource(R.string.server_hint), color = Palette.Muted, fontSize = 12.sp)
        }

        Section(stringResource(R.string.sms_title)) {
            Text(stringResource(R.string.sms_body), fontSize = 13.sp)
            OutlinedTextField(
                sms, { sms = it }, label = { Text(stringResource(R.string.sms_number)) }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.fillMaxWidth(),
            )
            Button(onClick = {
                vm.setSmsNumber(sms)
                if (sms.isNotBlank()) smsPermission.launch(Manifest.permission.SEND_SMS)
            }) { Text(stringResource(R.string.save)) }
        }

        Section(stringResource(R.string.mesh)) {
            ToggleRow(stringResource(R.string.mesh_active), stringResource(R.string.mesh_active_sub), running) { vm.setMesh(it) }
            ToggleRow(stringResource(R.string.relay_only_title), stringResource(R.string.relay_only_sub), relayOnly) { vm.setRelayOnly(it) }
            Text(stringResource(R.string.chain_title), Modifier.padding(top = 6.dp))
            Text(stringResource(R.string.chain_sub), color = Palette.Muted, fontSize = 12.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                (0..ChainRules.MAX_POSITION).forEach { p ->
                    FilterChip(
                        selected = chainPosition == p,
                        onClick = { vm.setChainPosition(p) },
                        label = { Text(if (p == ChainRules.OFF) stringResource(R.string.chain_off) else "$p") },
                    )
                }
            }
        }

        Section(stringResource(R.string.security)) {
            Text(stringResource(R.string.sec_signed))
            Text(
                stringResource(if (serverKey != null) R.string.sec_key_saved else R.string.sec_key_missing),
                color = if (serverKey != null) Palette.Ok else Palette.High,
            )
            Text(
                stringResource(if (serverEncKey != null) R.string.sec_sealed else R.string.sec_not_sealed),
                color = if (serverEncKey != null) Palette.Ok else Palette.High,
            )
        }

        Section(stringResource(R.string.data)) {
            OutlinedButton(onClick = { confirmClear = true }) { Text(stringResource(R.string.delete_all)) }
        }

        Section(stringResource(R.string.how_works)) {
            Text(stringResource(R.string.how_1))
            Text(stringResource(R.string.how_2))
            Text(stringResource(R.string.how_3))
            Text(stringResource(R.string.how_4))
        }
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text(stringResource(R.string.delete_q)) },
            text = { Text(stringResource(R.string.delete_body)) },
            confirmButton = { TextButton(onClick = { vm.clearAll(); confirmClear = false }) { Text(stringResource(R.string.delete)) } },
            dismissButton = { TextButton(onClick = { confirmClear = false }) { Text(stringResource(R.string.cancel)) } },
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
