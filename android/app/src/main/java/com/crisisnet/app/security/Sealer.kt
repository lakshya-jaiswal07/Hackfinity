package com.crisisnet.app.security

import com.crisisnet.app.model.MeshMessage
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.math.BigInteger
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.PublicKey
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * Encrypts an SOS's location and note to the control room, so the phones relaying it
 * can't read where the victim is. ECIES, matching backend/app/security.py byte for byte:
 *
 *   blob = base64( 0x01 | ephemeral P-256 point, uncompressed (65) | nonce (12) | AES-256-GCM ciphertext+tag )
 *   key  = HKDF-SHA256(ikm = ECDH shared x, salt = ephemeral point, info = "crisisnet-seal-v1")
 *   AAD  = message id;  plaintext = {"lat":..,"lng":..,"note":..}
 *
 * The signature still covers the plaintext; the server decrypts before checking it.
 */
object Sealer {
    @Serializable
    data class Fields(val lat: Double, val lng: Double, val note: String? = null)

    private val json = Json { explicitNulls = true }
    private val info = "crisisnet-seal-v1".toByteArray()
    private val random = SecureRandom()

    /** Sealed copy of [m], or [m] unchanged if there is no control-room key yet or it is already sealed. */
    fun seal(m: MeshMessage, serverEncKeyB64: String?): MeshMessage {
        if (serverEncKeyB64.isNullOrBlank() || m.sealed != null) return m
        val server = runCatching {
            KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(Base64.getDecoder().decode(serverEncKeyB64)))
        }.getOrNull() ?: return m
        val blob = seal(server, m.id, Fields(m.lat, m.lng, m.note))
        return m.copy(lat = 0.0, lng = 0.0, note = null, sealed = blob)
    }

    fun seal(server: PublicKey, msgId: String, fields: Fields): String {
        val gen = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }
        val eph = gen.generateKeyPair()
        val point = uncompressed(eph.public as ECPublicKey)
        val shared = KeyAgreement.getInstance("ECDH").run { init(eph.private); doPhase(server, true); generateSecret() }
        val nonce = ByteArray(12).also(random::nextBytes)
        val ct = Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, SecretKeySpec(hkdf(shared, point), "AES"), GCMParameterSpec(128, nonce))
            updateAAD(msgId.toByteArray())
            doFinal(json.encodeToString(Fields.serializer(), fields).toByteArray())
        }
        return Base64.getEncoder().encodeToString(byteArrayOf(1) + point + nonce + ct)
    }

    /** HKDF-SHA256 (RFC 5869), one 32-byte block. */
    internal fun hkdf(ikm: ByteArray, salt: ByteArray): ByteArray {
        val prk = Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(salt, "HmacSHA256")); doFinal(ikm) }
        return Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(prk, "HmacSHA256")); doFinal(info + 1) }
    }

    internal fun uncompressed(k: ECPublicKey): ByteArray =
        byteArrayOf(4) + fixed32(k.w.affineX) + fixed32(k.w.affineY)

    private fun fixed32(n: BigInteger): ByteArray {
        val b = n.toByteArray().let { if (it.size > 32) it.copyOfRange(it.size - 32, it.size) else it }
        return ByteArray(32 - b.size) + b
    }
}
