package com.crisisnet.app

import com.crisisnet.app.model.MeshMessage
import com.crisisnet.app.sync.SmsFallback
import org.junit.Assert.assertEquals
import org.junit.Test

class SmsFallbackTest {
    @Test
    fun encodesTheFormatTheServerParses() {
        val m = MeshMessage(
            id = "3b8d6f1e-2c4a-4e8b-9f10-5a6b7c8d9e0f", type = "SOS", originDeviceId = "phone-test",
            lat = 19.076, lng = -72.8777, accuracyM = 12.7, urgency = 1, needs = listOf("MEDICAL", "FOOD_WATER"),
            peopleCount = 4, note = "water | rising", createdAt = 1, expiresAt = 2, signature = "SIG",
        )
        assertEquals(
            "CN1|3b8d6f1e-2c4a-4e8b-9f10-5a6b7c8d9e0f|phone-test|19076000|-72877700|12|1|MF|4|1|2|SIG|water | rising",
            SmsFallback.encode(m),
        )
    }
}
