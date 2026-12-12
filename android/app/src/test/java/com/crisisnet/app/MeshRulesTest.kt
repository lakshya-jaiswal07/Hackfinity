package com.crisisnet.app

import com.crisisnet.app.mesh.Frame
import com.crisisnet.app.mesh.FrameCodec
import com.crisisnet.app.mesh.MeshRules
import com.crisisnet.app.mesh.MeshRules.Decision
import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.model.WireJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MeshRulesTest {
    private val now = 1_765_526_400_000
    private val sos = MeshMessage(
        id = "11111111-1111-4111-8111-111111111111", type = "SOS", originDeviceId = "phone-asha",
        lat = 12.9, lng = 77.6, accuracyM = 10.0, urgency = 0, needs = listOf("TRAPPED"),
        createdAt = now - 60_000, expiresAt = now + 3_600_000, hopCount = 1,
        relayPath = listOf("phone-asha", "phone-ravi"),
    )

    @Test
    fun receivingAppendsMeToThePath() {
        val d = MeshRules.onReceive(sos, "phone-meera", now, alreadyHave = false) as Decision.Keep
        assertEquals(listOf("phone-asha", "phone-ravi", "phone-meera"), d.message.relayPath)
        assertEquals(2, d.message.hopCount)
        assertEquals(sos.note, d.message.note) // content is never touched
    }

    @Test
    fun dropsDuplicatesExpiredLoopsAndTooManyHops() {
        assertEquals(Decision.Drop("duplicate"), MeshRules.onReceive(sos, "phone-meera", now, alreadyHave = true))
        assertEquals(Decision.Drop("expired"), MeshRules.onReceive(sos.copy(expiresAt = now), "phone-meera", now, false))
        assertEquals(Decision.Drop("loop"), MeshRules.onReceive(sos, "phone-ravi", now, false))
        val far = sos.copy(maxHops = 1)
        assertEquals(Decision.Drop("hop limit"), MeshRules.onReceive(far, "phone-meera", now, false))
    }

    @Test
    fun emptyPathStartsWithOrigin() {
        val d = MeshRules.onReceive(sos.copy(relayPath = emptyList(), hopCount = 0), "phone-b", now, false) as Decision.Keep
        assertEquals(listOf("phone-asha", "phone-b"), d.message.relayPath)
        assertEquals(1, d.message.hopCount)
    }

    @Test
    fun missingForInventory() {
        assertEquals(listOf("c"), MeshRules.missingFor(listOf("a", "b"), listOf("a", "c", "b")))
    }

    @Test
    fun framesRoundTripAndUseContractFieldNames() {
        val bytes = FrameCodec.encode(Frame.Msg(sos))
        val text = bytes.decodeToString()
        assertTrue(text.startsWith("{\"t\":\"msg\""))
        assertTrue("\"origin_device_id\":\"phone-asha\"" in text)
        assertFalse("ref_id" in text) // nulls are left out
        assertEquals(Frame.Msg(sos), FrameCodec.decode(bytes))
        assertEquals(Frame.Inventory(listOf("a")), FrameCodec.decode(FrameCodec.encode(Frame.Inventory(listOf("a")))))
        assertNull(FrameCodec.decode("garbage".toByteArray()))
    }

    @Test
    fun inventoryOf600IdsFitsInOneNearbyPayload() {
        val ids = List(MeshRules.MAX_INVENTORY) { java.util.UUID.randomUUID().toString() }
        assertTrue(FrameCodec.encode(Frame.Inventory(ids)).size < 32 * 1024)
    }

    @Test
    fun serverJsonWithUnknownFieldsStillParses() {
        val json = """{"id":"x","type":"SOS","origin_device_id":"p","lat":1.0,"lng":2.0,"accuracy_m":3.0,
            "created_at":1,"expires_at":2,"triage_score":80,"future_field":true}"""
        assertEquals("p", WireJson.decodeFromString(MeshMessage.serializer(), json).originDeviceId)
    }
}
