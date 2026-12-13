package com.crisisnet.app

import com.crisisnet.app.mesh.ChainRules
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ChainRulesTest {
    @Test fun `off keeps the plain device id`() {
        assertEquals("phone-3fa29c1b", ChainRules.endpointName("phone-3fa29c1b", ChainRules.OFF))
        assertEquals("phone-3fa29c1b" to ChainRules.OFF, ChainRules.parse("phone-3fa29c1b"))
    }

    @Test fun `position round-trips through the endpoint name`() {
        val name = ChainRules.endpointName("phone-3fa29c1b", 3)
        assertEquals("phone-3fa29c1b~3", name)
        assertEquals("phone-3fa29c1b" to 3, ChainRules.parse(name))
    }

    @Test fun `bad suffixes are ignored, not trusted`() {
        assertEquals("phone-a~x" to ChainRules.OFF, ChainRules.parse("phone-a~x"))
        assertEquals("phone-a~99" to ChainRules.OFF, ChainRules.parse("phone-a~99"))
        assertEquals("~2" to ChainRules.OFF, ChainRules.parse("~2"))
    }

    @Test fun `chain mode off connects to everyone`() {
        assertTrue(ChainRules.allowed(ChainRules.OFF, ChainRules.OFF))
        assertTrue(ChainRules.allowed(ChainRules.OFF, 4))
    }

    @Test fun `chain mode only connects to direct neighbours`() {
        assertTrue(ChainRules.allowed(2, 1))
        assertTrue(ChainRules.allowed(2, 3))
        assertFalse(ChainRules.allowed(2, 2))
        assertFalse(ChainRules.allowed(2, 4))
        assertFalse(ChainRules.allowed(1, 4))
        assertFalse(ChainRules.allowed(2, ChainRules.OFF)) // phones outside the chain stay out
    }

    @Test fun `four phones form exactly a line`() {
        val links = (1..4).flatMap { a -> (1..4).filter { b -> a < b && ChainRules.allowed(a, b) }.map { a to it } }
        assertEquals(listOf(1 to 2, 2 to 3, 3 to 4), links)
    }
}
