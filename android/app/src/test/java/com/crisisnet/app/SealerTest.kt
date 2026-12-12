package com.crisisnet.app

import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.security.Sealer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Test
import java.io.File
import java.math.BigInteger
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.interfaces.ECPublicKey
import java.security.spec.ECPrivateKeySpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

class SealerTest {
    // The backend test server's encryption key (SERVER_KEY_SEED=test-server-key -> seed "test-server-key|enc").
    private val serverPubB64 =
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAETk+y5KM2WwF+uMcw6NAgRRU+9CZHYZF8PcvKwBCdVOePFmt/lxLMTVv2LEu/JEMFFLSf9f8G0nroRbWUbkj3ag=="
    private val serverPub = KeyFactory.getInstance("EC")
        .generatePublic(X509EncodedKeySpec(Base64.getDecoder().decode(serverPubB64))) as ECPublicKey

    /** Same derivation as backend security.key_from_seed. */
    private fun serverPriv() = run {
        val n = serverPub.params.order
        val d = BigInteger(1, MessageDigest.getInstance("SHA-256").digest("test-server-key|enc".toByteArray()))
            .mod(n.subtract(BigInteger.ONE)).add(BigInteger.ONE)
        KeyFactory.getInstance("EC").generatePrivate(ECPrivateKeySpec(d, serverPub.params))
    }

    /** What the server does, written independently here to check the format. */
    private fun open(blobB64: String, id: String): String {
        val raw = Base64.getDecoder().decode(blobB64)
        assertEquals(1, raw[0].toInt())
        val point = raw.copyOfRange(1, 66)
        val x = BigInteger(1, point.copyOfRange(1, 33)); val y = BigInteger(1, point.copyOfRange(33, 65))
        val eph = KeyFactory.getInstance("EC").generatePublic(
            java.security.spec.ECPublicKeySpec(java.security.spec.ECPoint(x, y), serverPub.params))
        val shared = KeyAgreement.getInstance("ECDH").run { init(serverPriv()); doPhase(eph, true); generateSecret() }
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE, SecretKeySpec(Sealer.hkdf(shared, point), "AES"), GCMParameterSpec(128, raw.copyOfRange(66, 78)))
            updateAAD(id.toByteArray())
            String(doFinal(raw.copyOfRange(78, raw.size)))
        }
    }

    private val msg = MeshMessage(
        id = "3b8d6f1e-2c4a-4e8b-9f10-5a6b7c8d9e0f", type = "SOS", originDeviceId = "phone-test",
        lat = 19.076, lng = 72.8777, accuracyM = 12.0, urgency = 0, needs = listOf("TRAPPED"),
        note = "Roof, 3 kids · छत पर", createdAt = 1_750_000_000_000, expiresAt = 1_750_086_400_000,
    )

    @Test
    fun sealHidesFieldsAndRoundTrips_andWritesFixtureForServer() {
        val sealed = Sealer.seal(msg, serverPubB64)
        assertEquals(0.0, sealed.lat, 0.0)
        assertNull(sealed.note)
        val plain = Json.parseToJsonElement(open(sealed.sealed!!, msg.id)).toString()
        assertEquals(Json.parseToJsonElement("""{"lat":19.076,"lng":72.8777,"note":"Roof, 3 kids · छत पर"}""").toString(), plain)

        File("build/android_sealed_message.json").writeText(buildJsonObject {
            put("id", msg.id)
            put("sealed", sealed.sealed)
            put("expected", Json.parseToJsonElement(plain))
        }.toString())
    }

    @Test
    fun noKeyOrAlreadySealedLeavesMessageAlone() {
        assertSame(msg, Sealer.seal(msg, null))
        val once = Sealer.seal(msg, serverPubB64)
        assertSame(once, Sealer.seal(once, serverPubB64))
    }
}
