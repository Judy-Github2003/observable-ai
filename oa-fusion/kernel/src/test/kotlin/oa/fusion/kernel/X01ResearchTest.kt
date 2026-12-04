// Codex, 2026-12-04. Exercise the historical M1-to-B0 bridge on attributable local observations.
package oa.fusion.kernel

import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertTrue

class X01ResearchTest {
    @Test
    fun inducedM1CategoryNeedsBridgeAndB0VerificationBeforeConsumption() {
        val db = Files.createTempDirectory("oa-x01-").resolve("capabilities.sqlite")
        val blocked = X01Research.demonstrate(db, setOf("X01-COMPILE"))
        assertEquals("bridge_disabled", blocked.result.reason)
        assertEquals(setOf("ABDMNV-VIEW"), blocked.consumed)
        val deferred = X01Research.demonstrate(db, setOf("B0-REG"))
        assertEquals("UNVERIFIED_BY_B0", deferred.evidence["candidate_trust"])
        assertEquals("consumer_disabled", deferred.result.reason)
        assertTrue(Files.notExists(db))
        val restored = X01Research.demonstrate(db)
        assertEquals("true", restored.result.value)
        assertEquals("4", restored.evidence["holdout_passed"])
        assertNotEquals(restored.evidence["m1_hash"], restored.evidence["b0_hash"])
        assertEquals(setOf("ABDMNV-VIEW", "X01-COMPILE", "B0-REG", "B0-IR", "B0-INTERPRET"), restored.consumed)
        assertEquals(restored.evidence["b0_hash"], restored.result.capabilityHash)
        assertTrue(Files.exists(db))
    }
}

