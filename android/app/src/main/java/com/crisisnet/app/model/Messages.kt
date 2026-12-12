package com.crisisnet.app.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * The wire contract shared with the server. Field names match docs/API_CONTRACT.md exactly.
 * A phone creates a [MeshMessage]; relays only ever change [hopCount] and [relayPath].
 */
@Serializable
data class MeshMessage(
    val id: String,                                   // UUID made on the origin phone (dedup key)
    val type: String,                                 // "SOS" or "STATUS"
    @SerialName("ref_id") val refId: String? = null,  // STATUS: the SOS it updates
    @SerialName("origin_device_id") val originDeviceId: String,
    val lat: Double,
    val lng: Double,
    @SerialName("accuracy_m") val accuracyM: Double,
    val urgency: Int? = null,                         // 0 critical, 1 high, 2 medium
    val needs: List<String> = emptyList(),
    @SerialName("people_count") val peopleCount: Int = 1,
    val note: String? = null,
    @SerialName("created_at") val createdAt: Long,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("hop_count") val hopCount: Int = 0,
    @SerialName("max_hops") val maxHops: Int = 10,
    @SerialName("relay_path") val relayPath: List<String> = emptyList(),
    val signature: String? = null,
    @SerialName("public_key") val publicKey: String? = null,
    // lat/lng/note encrypted to the control room (see security/Sealer.kt). When set, the
    // plaintext lat/lng are 0 and note is null, so relaying phones can't read where the victim is.
    val sealed: String? = null,
)

/** "Help is coming": created and signed by the control room, spread back through the mesh. */
@Serializable
data class Ack(
    val id: String,
    val type: String = "ACK",
    @SerialName("ack_for") val ackFor: String,
    val responder: String,
    val message: String,
    @SerialName("created_at") val createdAt: Long,
    @SerialName("expires_at") val expiresAt: Long,
    val signature: String? = null,
)

// ---- gateway upload (POST /api/v1/sync) ----

@Serializable
data class SyncRequest(
    @SerialName("gateway_device_id") val gatewayDeviceId: String,
    @SerialName("last_ack_sync") val lastAckSync: Long?,
    val messages: List<MeshMessage>,
)

@Serializable
data class Rejected(val id: String? = null, val reason: String, val detail: String = "")

@Serializable
data class SyncResponse(
    val accepted: List<String>,
    val duplicates: List<String>,
    val rejected: List<Rejected>,
    val acks: List<Ack>,
    @SerialName("server_time") val serverTime: Long,
)

@Serializable
data class ServerKey(
    val algorithm: String,
    @SerialName("public_key") val publicKey: String,
    @SerialName("encryption_key") val encryptionKey: String? = null,
)

/** English labels, for logs. The screens use translated labels (ui/Labels.kt). */
object Needs {
    val ALL = listOf("MEDICAL", "TRAPPED", "FOOD_WATER", "EVACUATION", "SHELTER", "OTHER")
    private val LABEL = mapOf(
        "MEDICAL" to "Medical", "TRAPPED" to "Trapped", "FOOD_WATER" to "Food / water",
        "EVACUATION" to "Evacuation", "SHELTER" to "Shelter", "OTHER" to "Other",
    )
    fun label(need: String) = LABEL[need] ?: need
    fun text(needs: List<String>) = needs.joinToString(" · ") { label(it) }
}

object Urgency {
    const val CRITICAL = 0
    const val HIGH = 1
    const val MEDIUM = 2
    fun label(u: Int?) = when (u) { 0 -> "Critical"; 1 -> "High"; 2 -> "Medium"; else -> "Update" }
}

/** JSON settings for everything that goes over the air or to the server. */
val WireJson = Json {
    ignoreUnknownKeys = true   // newer phones may add fields
    explicitNulls = false      // omit null fields
    encodeDefaults = true
}
