package com.crisisnet.app.security

import com.crisisnet.app.model.Ack
import com.crisisnet.app.model.MeshMessage
import java.io.ByteArrayOutputStream
import java.security.KeyFactory
import java.security.PrivateKey
import java.security.PublicKey
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

/**
 * The exact bytes that get signed. Must match backend/app/security.py byte for byte:
 * each field written as a netstring `<utf8-length>:<value>,`.
 * Only fields that never change in transit are included (relays edit hop_count / relay_path).
 */
object Canonical {
    fun bytes(fields: List<String>): ByteArray {
        val out = ByteArrayOutputStream()
        for (f in fields) {
            val b = f.toByteArray(Charsets.UTF_8)
            out.write("${b.size}:".toByteArray(Charsets.UTF_8))
            out.write(b)
            out.write(','.code)
        }
        return out.toByteArray()
    }

    fun messageFields(m: MeshMessage): List<String> = listOf(
        "crisisnet-sos-v1",
        m.id,
        m.type,
        m.refId ?: "",
        m.originDeviceId,
        microDegrees(m.lat),
        microDegrees(m.lng),
        m.urgency?.toString() ?: "",
        m.needs.toSortedSet().joinToString(","),
        m.peopleCount.toString(),
        m.note ?: "",
        m.createdAt.toString(),
        m.expiresAt.toString(),
    )

    fun ackFields(a: Ack): List<String> = listOf(
        "crisisnet-ack-v1", a.id, a.ackFor, a.responder, a.message, a.createdAt.toString(), a.expiresAt.toString(),
    )

    /** Coordinates as integers so float formatting can never differ between Kotlin and Python. */
    private fun microDegrees(x: Double) = Math.round(x * 1_000_000).toString()
}

/** ECDSA P-256 with SHA-256; keys are base64 X.509 DER, signatures base64 DER. */
object Ecdsa {
    private val b64e = Base64.getEncoder()
    private val b64d = Base64.getDecoder()

    fun sign(key: PrivateKey, data: ByteArray): String =
        b64e.encodeToString(Signature.getInstance("SHA256withECDSA").run {
            initSign(key); update(data); sign()
        })

    fun publicKeyBase64(key: PublicKey): String = b64e.encodeToString(key.encoded)

    /** False for anything that is not a valid signature (bad base64, wrong key, tampered data...). */
    fun verify(publicKeyB64: String, signatureB64: String, data: ByteArray): Boolean = try {
        val key = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(b64d.decode(publicKeyB64)))
        Signature.getInstance("SHA256withECDSA").run {
            initVerify(key); update(data); verify(b64d.decode(signatureB64))
        }
    } catch (e: Exception) {
        false
    }

    fun verifyAck(ack: Ack, serverKeyB64: String): Boolean =
        ack.signature != null && verify(serverKeyB64, ack.signature, Canonical.bytes(Canonical.ackFields(ack)))
}
