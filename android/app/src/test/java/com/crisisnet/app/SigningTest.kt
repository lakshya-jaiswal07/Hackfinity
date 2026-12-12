package com.crisisnet.app

import com.crisisnet.app.model.Ack
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.model.WireJson
import com.crisisnet.app.security.Canonical
import com.crisisnet.app.security.Ecdsa
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.security.KeyPairGenerator
import java.security.spec.ECGenParameterSpec

/** Kotlin and Python must sign exactly the same bytes, or nothing verifies. */
class SigningTest {
    private val vector = MeshMessage(
        id = "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f", type = "SOS", originDeviceId = "phone-a1",
        lat = 12.9716, lng = 77.5946, accuracyM = 15.0, urgency = 0, needs = listOf("TRAPPED", "MEDICAL"),
        peopleCount = 3, note = "Help | ünïcode 🌊", createdAt = 1765526400000, expiresAt = 1765612800000,
        hopCount = 3, relayPath = listOf("phone-a1", "x", "y", "z"),
    )

    @Test
    fun canonicalBytesMatchServerVector() {
        // Same literal as backend/tests/test_signing.py::VECTOR_CANONICAL
        val expected = "16:crisisnet-sos-v1,36:3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f,3:SOS,0:,8:phone-a1,8:12971600," +
            "8:77594600,1:0,15:MEDICAL,TRAPPED,1:3,21:Help | ünïcode 🌊,13:1765526400000,13:1765612800000,"
        assertEquals(expected, Canonical.bytes(Canonical.messageFields(vector)).decodeToString())
    }

    @Test
    fun verifiesAckSignedByPythonServer() {
        val ack = Ack(
            id = "b7e0c1d2-3a4f-4e5b-8c6d-7e8f9a0b1c2d", ackFor = "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f",
            responder = "NDRF Team 4", message = "Boat dispatched, ETA 20 min",
            createdAt = 1765527000000, expiresAt = 1765613400000,
            signature = "MEUCIBJY0hcXxO6BsmCJ2ZAYOBdfAddQjVwxdUG5cM8uOvo2AiEA8JqMrlHZGD/q1woNxfHZqQQL0c2l/p80nzI8Fzatx+I=",
        )
        val serverKey = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEOmxK4X5EynmilaqYr9WhnyD0gB7OvLrA4crn7yZiiKoIf0aZddiXzcGYjyoPIX+GLhDKmX0E1w0LegNlqRy0kw=="
        assertTrue(Ecdsa.verifyAck(ack, serverKey))
        assertFalse(Ecdsa.verifyAck(ack.copy(message = "Stay home, nobody is coming"), serverKey)) // forged
        assertFalse(Ecdsa.verifyAck(ack.copy(signature = null), serverKey))
        assertFalse(Ecdsa.verifyAck(ack, "not-a-key"))
    }

    @Test
    fun signAndVerifyRoundTrip_andWriteFixtureForServer() {
        // A software key stands in for the Android Keystore key (same algorithm: EC P-256 / SHA256withECDSA).
        val kp = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val data = Canonical.bytes(Canonical.messageFields(vector))
        val signed = vector.copy(publicKey = Ecdsa.publicKeyBase64(kp.public), signature = Ecdsa.sign(kp.private, data))
        assertTrue(Ecdsa.verify(signed.publicKey!!, signed.signature!!, data))
        assertFalse(Ecdsa.verify(signed.publicKey!!, signed.signature!!, Canonical.bytes(Canonical.messageFields(signed.copy(note = "x")))))

        // The backend test suite verifies this Kotlin-made signature (backend/tests/fixtures/).
        File("build/android_signed_message.json").writeText(WireJson.encodeToString(MeshMessage.serializer(), signed))
    }
}
