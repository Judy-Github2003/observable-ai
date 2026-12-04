// Codex, 2026-12-04. Check traces, alternate rules and refusals from the migrated bounded mechanisms.
package oa.fusion.kernel

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import logic.capability.Expr

class HistoricalLearningTest {
    @Test
    fun predicateProgramUsesBothFieldsAndRefusesIncompleteEvidence() {
        val schema = listOf("r", "k", "u").associateWith { listOf("off", "on") }
        val evidence = listOf(
            LearningExample("e1", mapOf("r" to "off", "k" to "on", "u" to "off"), false),
            LearningExample("e2", mapOf("r" to "on", "k" to "off", "u" to "on"), false),
            LearningExample("e3", mapOf("r" to "on", "k" to "on", "u" to "off"), true),
            LearningExample("e4", mapOf("r" to "on", "k" to "on", "u" to "on"), true),
        )
        val open = HistoricalLearning.select(schema, evidence.take(3))
        assertEquals("AMBIGUOUS", open.status)
        assertNull(open.expression)
        assertTrue(open.suggestion.isNotEmpty() && evidence.take(3).none { it.fields == open.suggestion })

        val selected = HistoricalLearning.select(schema, evidence)
        assertEquals("IDENTIFIED", selected.status)
        assertTrue(selected.expression is Expr.And)
        assertEquals(30, selected.generated)
        val limited = HistoricalLearning.select(schema, evidence, 3)
        assertEquals("RESOURCE_LIMIT", limited.status)
        assertNull(limited.expression)
    }

    @Test
    fun mrxChoosesDifferentActionAfterRealNoCandidateAndStopsWithoutOracle() {
        val first = PlanningFeedback("lookup", "NO_CANDIDATE", 0, 1, 1, 0)
        val actions = listOf("IF", "DNF", "CNF")
        val decision = HistoricalLearning.replan(listOf(first), actions, 1, actions.toSet())
        assertEquals("CNF", decision.action)
        assertEquals("DYNAMIC_AFTER_NO_CANDIDATE_V1", decision.reason)
        assertEquals(setOf("MRX-SEARCH"), decision.mechanisms)

        val refused = HistoricalLearning.replan(listOf(first), actions, 0, actions.toSet())
        assertEquals("STOP", refused.action)
        assertEquals("NO_LEGAL_AFFORDABLE_ACTION", refused.reason)
    }

    @Test
    fun programDiscoveryUsesQueriedOutputAndDisjointHoldout() {
        val observations = linkedMapOf<Long, Long>()
        fun instrument(x: Long): Long = maxOf(0L, x - 5) - 1
        val initial = HistoricalProgramLearning.induce(observations)
        assertEquals(150, initial.candidateCount)
        assertEquals(9L, initial.nextQuery)

        var result = initial
        repeat(4) {
            result.nextQuery?.let { point ->
                observations[point] = instrument(point)
                result = HistoricalProgramLearning.induce(observations)
            }
        }
        assertEquals("IDENTIFIED", result.status)
        val candidate = assertNotNull(result.program)
        assertEquals(InferredProgram(ProgramFamily.HINGE, 5, -1), candidate)
        val holdout = listOf(-3L, 10L, 21L, 35L).associateWith(::instrument)
        assertEquals("VERIFIED", HistoricalProgramLearning.verify(candidate, observations, holdout).status)
        assertEquals(
            listOf(21L),
            HistoricalProgramLearning.verify(candidate, observations, holdout + (21L to 0L)).failedInputs,
        )
        assertEquals(2L, InferredProgram(ProgramFamily.RESIDUE, 3, 0).predict(-1L))
    }

    @Test
    fun iocUsesRegistryForTwoStepGoalAndKeepsContradiction() {
        val facts = listOf(
            IocFact("Mass", "pin", "7.5", "kg", "weight"),
            IocFact("Length", "pin", "0.2", "m", "side-a"),
            IocFact("Width", "pin", "0.25", "m", "side-b"),
            IocFact("Height", "pin", "0.1", "m", "side-c"),
            IocFact("Height", "other", "1", "m", "wrong-entity"),
        )
        val solved = HistoricalIoc.solve("Density", "pin", facts, shape = "cuboid")
        assertEquals("SUCCESS", solved.status)
        assertEquals("1500", solved.value)
        assertEquals("kg/m3", solved.unit)
        assertEquals(listOf("method.cuboid_volume", "method.density"), solved.methods)
        assertEquals(setOf("weight", "side-a", "side-b", "side-c"), solved.evidence.toSet())
        assertEquals(setOf("IOC-REG"), solved.mechanisms)

        val contradicted = HistoricalIoc.solve(
            "Density", "pin", facts + IocFact("Height", "pin", "0.2", "m", "height-conflict"), shape = "cuboid",
        )
        assertEquals("AMBIGUOUS", contradicted.status)
        assertTrue(contradicted.evidence.isEmpty())
        assertEquals("BUDGET_EXCEEDED", HistoricalIoc.solve("Density", "pin", facts, "cuboid", maxExpansions = 0).status)
    }
}
