package com.crisisnet.app.mesh

import com.crisisnet.app.model.Ack
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.model.WireJson
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * What phones say to each other over Nearby Connections. One frame = one payload.
 *
 *  inv  "these are the message ids I carry"  -> the neighbour sends back what I'm missing
 *  msg  one SOS / STATUS message
 *  ack  one ACK from the control room
 *  rcpt "the control room already has these ids" (so every phone can show "Delivered ✓")
 */
@Serializable
sealed interface Frame {
    @Serializable @SerialName("inv")
    data class Inventory(val have: List<String>) : Frame

    @Serializable @SerialName("msg")
    data class Msg(val m: MeshMessage) : Frame

    @Serializable @SerialName("ack")
    data class AckMsg(val a: Ack) : Frame

    @Serializable @SerialName("rcpt")
    data class Receipt(val delivered: List<String>) : Frame
}

object FrameCodec {
    private val json = Json(WireJson) { classDiscriminator = "t" }

    fun encode(frame: Frame): ByteArray = json.encodeToString(Frame.serializer(), frame).toByteArray()

    /** Null for anything that is not a valid frame (old app versions, garbage). */
    fun decode(bytes: ByteArray): Frame? = try {
        json.decodeFromString(Frame.serializer(), bytes.decodeToString())
    } catch (e: Exception) {
        null
    }
}
