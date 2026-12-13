package com.crisisnet.app.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Place
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ButtonDefaults
import androidx.compose.foundation.layout.height
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import com.crisisnet.app.R
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel

/** Runtime permissions the mesh needs (Nearby uses Bluetooth, Wi-Fi and location). */
private fun meshPermissions(): List<String> = buildList {
    add(Manifest.permission.ACCESS_FINE_LOCATION)
    add(Manifest.permission.ACCESS_COARSE_LOCATION)
    if (Build.VERSION.SDK_INT >= 31) {
        add(Manifest.permission.BLUETOOTH_SCAN)
        add(Manifest.permission.BLUETOOTH_ADVERTISE)
        add(Manifest.permission.BLUETOOTH_CONNECT)
    }
    if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.NEARBY_WIFI_DEVICES)
}

private fun missing(context: Context) = meshPermissions().filter {
    ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED
}

@Composable
fun CrisisNetRoot(vm: MainViewModel = viewModel()) {
    val context = LocalContext.current
    var missingPerms by remember { mutableStateOf(missing(context)) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        missingPerms = missing(context)
    }
    val ask = {
        val extra = if (Build.VERSION.SDK_INT >= 33) listOf(Manifest.permission.POST_NOTIFICATIONS) else emptyList()
        launcher.launch((meshPermissions() + extra).toTypedArray())
    }

    if (missingPerms.isNotEmpty()) {
        PermissionScreen(onGrant = ask, onOpenSettings = {
            context.startActivity(
                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))
            )
        })
        return
    }
    LaunchedEffect(Unit) { vm.onPermissionsGranted() }
    MainScaffold(vm)
}

@Composable
private fun MainScaffold(vm: MainViewModel) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { vm.events.collect { snackbar.showSnackbar(it) } }

    Scaffold(
        containerColor = Palette.Storm,
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            Column {
                HorizontalDivider(color = Palette.Rule)
                NavigationBar(containerColor = Palette.Storm, tonalElevation = 0.dp) {
                    val colors = NavigationBarItemDefaults.colors(
                        selectedIconColor = Palette.Manila, selectedTextColor = Palette.Manila,
                        unselectedIconColor = Palette.Muted, unselectedTextColor = Palette.Muted,
                        indicatorColor = Palette.StormRaised,
                    )
                    NavigationBarItem(tab == 0, { tab = 0 }, { Icon(Icons.Filled.Warning, null) }, label = { Text(stringResource(R.string.nav_sos)) }, colors = colors)
                    NavigationBarItem(tab == 1, { tab = 1 }, { Icon(Icons.Filled.Place, null) }, label = { Text(stringResource(R.string.nav_map)) }, colors = colors)
                    NavigationBarItem(tab == 2, { tab = 2 }, { Icon(Icons.Filled.Share, null) }, label = { Text(stringResource(R.string.nav_mesh)) }, colors = colors)
                    NavigationBarItem(tab == 3, { tab = 3 }, { Icon(Icons.Filled.Settings, null) }, label = { Text(stringResource(R.string.nav_settings)) }, colors = colors)
                }
            }
        },
    ) { padding ->
        val modifier = Modifier.padding(padding).fillMaxSize()
        when (tab) {
            0 -> SosScreen(vm, modifier)
            1 -> MapScreen(vm, modifier)
            2 -> MeshScreen(vm, modifier)
            else -> SettingsScreen(vm, modifier)
        }
    }
}

@Composable
private fun PermissionScreen(onGrant: () -> Unit, onOpenSettings: () -> Unit) {
    Scaffold(containerColor = Palette.Storm) { padding ->
        Column(
            Modifier.padding(padding).padding(horizontal = 24.dp, vertical = 32.dp).fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("CrisisNet", style = MaterialTheme.typography.displaySmall, color = Palette.Manila)
            Text(stringResource(R.string.perm_tagline), style = MaterialTheme.typography.titleLarge, color = Palette.Fog)
            Text(stringResource(R.string.perm_body), style = MaterialTheme.typography.bodyLarge, color = Palette.Muted)
            Button(
                onClick = onGrant, modifier = Modifier.fillMaxWidth().padding(top = 12.dp).height(56.dp),
                shape = MaterialTheme.shapes.medium,
                colors = ButtonDefaults.buttonColors(containerColor = Palette.Manila, contentColor = Palette.Ink),
            ) { Text(stringResource(R.string.perm_allow), style = MaterialTheme.typography.labelLarge) }
            TextButton(onClick = onOpenSettings) { Text(stringResource(R.string.perm_open_settings), color = Palette.Fog) }
        }
    }
}
