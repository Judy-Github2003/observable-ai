// Codex, 2026-12-04. Development cases for the imported finite research mechanisms and their live B0 consumer.
package oa.fusion.kernel

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class HistoricalResearchTest {
    @Test
    fun gnjvUpdatesFromDisclosedInterventionsAndRejectsHiddenTarget() {
        val baseline = HistoricalResearchKernel.run("GNJV-DO", listOf("00", "Y=1"))
        assertEquals("UNKNOWN", baseline.result.status)
        val data = listOf("00", "Y=1", "00/X=1/11")
        val active = HistoricalResearchKernel.run("GNJV-DO", data)
        assertEquals("01", active.result.value)
        assertEquals("1", active.evidence["surviving"])
        assertEquals(setOf("GNJV-DO"), active.consumed)
        assertEquals("UNKNOWN", HistoricalResearchKernel.run("GNJV-DO", data, setOf("GNJV-DO")).result.status)
        assertEquals(active, HistoricalResearchKernel.run("GNJV-DO", data))
        assertEquals("REJECTED", HistoricalResearchKernel.run("GNJV-DO", listOf("00", "U=0")).result.status)
    }

    @Test
    fun dmrvEmpiricalStrategySelectsTypedProgramForUnseenProbe() {
        val rows = (0..14).joinToString(",") { input -> input.toString() + ":" + if ((input and 3) == 3) "1" else "0" }
        val data = listOf("15", rows, "GLOBAL", "declarative-feedback|ADD_BINARY|1")
        val active = HistoricalResearchKernel.run("DMRV-SELECT", data)
        assertEquals("ADD_BINARY", active.evidence["action"])
        assertEquals("B:0:1:AND", active.evidence["program"])
        assertEquals("true", active.result.value)
        assertEquals(setOf("DMRV-SELECT", "B0-IR", "B0-INTERPRET"), active.consumed)
        assertEquals("consumer_disabled", HistoricalResearchKernel.run("DMRV-SELECT", data, setOf("B0-IR")).result.reason)
        assertEquals("no_identified_program", HistoricalResearchKernel.run("DMRV-SELECT", listOf("15", rows, "BASE_ONLY")).result.reason)
        assertEquals(active, HistoricalResearchKernel.run("DMRV-SELECT", data))
    }

    @Test
    fun bmnvRoutesTheLearnedConceptIntoDifferentTargetWrappers() {
        val bits = (0..7).map { i -> i.toString(2).padStart(3, '0') }
        fun concept(word: String) = word[0] != word[1]
        fun label(value: Boolean) = if (value) "1" else "0"
        val source = bits.joinToString(",") { triple -> triple + ":0:" + label(concept(triple)) }
        val target = bits.flatMap { triple -> (0..1).map { context -> triple to context } }
            .filter { (triple, context) -> triple != "101" || context != 0 }
            .joinToString(",") { (triple, context) -> triple + ":" + context + ":" + label(concept(triple) xor (context == 1)) }
        val input = listOf("101:0", source, target, "MEMORY")
        val active = HistoricalResearchKernel.run("BMNV-MEM", input)
        val scratch = HistoricalResearchKernel.run("BMNV-MEM", input.dropLast(1) + "SCRATCH")
        assertEquals("true", active.result.value)
        assertEquals(active.result.value, scratch.result.value)
        assertEquals("30", active.evidence["target_measurements"])
        assertEquals("45", scratch.evidence["target_measurements"])
        assertNotNull(active.evidence["memo_hash"])
        assertTrue("BMNV-MEM" in active.consumed)
        assertTrue("B0-INTERPRET" in active.consumed)
        assertEquals("mechanism_disabled", HistoricalResearchKernel.run("BMNV-MEM", input, setOf("BMNV-MEM")).result.reason)
        assertEquals(active, HistoricalResearchKernel.run("BMNV-MEM", input))
    }
}

