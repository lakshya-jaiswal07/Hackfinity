package com.crisisnet.app.data

import android.content.Context
import androidx.core.content.edit
import com.crisisnet.app.BuildConfig
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.util.UUID

/** Small key-value settings. Values the UI shows are also exposed as StateFlows. */
class Settings(context: Context) {
    private val prefs = context.getSharedPreferences("crisisnet", Context.MODE_PRIVATE)

    /** Random, stable id for this phone, e.g. "phone-3fa29c1b". Appears in relay paths. */
    val deviceId: String = prefs.getString("device_id", null)
        ?: "phone-${UUID.randomUUID().toString().take(8)}".also { id -> prefs.edit { putString("device_id", id) } }

    private val _serverUrl = MutableStateFlow(prefs.getString("server_url", null) ?: BuildConfig.DEFAULT_SERVER_URL)
    val serverUrl: StateFlow<String> = _serverUrl
    fun setServerUrl(url: String) {
        val clean = url.trim().trimEnd('/')
        prefs.edit { putString("server_url", clean) }
        _serverUrl.value = clean
    }

    /** Demo switch: behave as if there is no internet (only relay, never upload). */
    private val _relayOnly = MutableStateFlow(prefs.getBoolean("relay_only", false))
    val relayOnly: StateFlow<Boolean> = _relayOnly
    fun setRelayOnly(on: Boolean) {
        prefs.edit { putBoolean("relay_only", on) }
        _relayOnly.value = on
    }

    /** The control room's public key: built into the app (-PserverKey) or cached the first time we are online. */
    private val _serverKey = MutableStateFlow(
        prefs.getString("server_key", null) ?: BuildConfig.BUILT_IN_SERVER_KEY.ifBlank { null })
    val serverKey: StateFlow<String?> = _serverKey
    fun setServerKey(key: String) {
        prefs.edit { putString("server_key", key) }
        _serverKey.value = key
    }

    /** ACK cursor: the server_time of our last successful sync. */
    var lastAckSync: Long?
        get() = prefs.getLong("last_ack_sync", -1).takeIf { it >= 0 }
        set(v) = prefs.edit { if (v == null) remove("last_ack_sync") else putLong("last_ack_sync", v) }

    private val _lastSync = MutableStateFlow(prefs.getString("last_sync", null))
    val lastSync: StateFlow<String?> = _lastSync
    fun setLastSync(text: String) {
        prefs.edit { putString("last_sync", text) }
        _lastSync.value = text
    }
}
