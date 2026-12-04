// Codex, 2026-12-04. Reproduce formal and lifecycle invariants for historical B0 and the fusion adapters.
package oa.fusion.kernel

import java.nio.file.Files
import java.sql.DriverManager
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFails
import kotlin.test.assertFalse
import kotlin.test.assertNotEquals
import kotlin.test.assertTrue
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityComposer
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityInterpreter
import logic.capability.ComposeBudget
import logic.capability.ComposeRequest
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.InMemoryResolver

class KernelTest {
    @Test
    fun exactArithmeticAndUnits() {
        val digits = "999999999999999999999999999999999999"
        assertEquals("1000000000000000000000000000000000000", FormalKernel.math("+", digits, "1", "个").value)
        assertEquals("0.3", FormalKernel.math("+", "0.1", "0.2").value)
        assertEquals("unit_mismatch", FormalKernel.math("-", "5", "2", "cm", "kg").reason)
        assertEquals("division_by_zero", FormalKernel.math("/", "2", "0").reason)
        assertEquals("non_terminating_decimal", FormalKernel.math("/", "1", "3").reason)
        assertEquals("true", FormalKernel.math("==", "2", "2.00").value)
        assertEquals("m*m", FormalKernel.math("*", "2", "4", "m").unit)
    }

    @Test
    fun nativeB0BooleanLogicKeepsUnknownAndLazyArms() {
        assertEquals("false", FormalKernel.logic("unknown AND false").value)
        assertEquals("true", FormalKernel.logic("(true OR false) AND NOT false").value)
        assertEquals("UNKNOWN", FormalKernel.logic("unknown AND true").status)
        assertEquals("true", FormalKernel.logic("IF", listOf("false", "unknown", "true")).value)
        assertEquals(setOf("B0-IR", "B0-INTERPRET"), FormalKernel.logic("unknown OR true").mechanisms)
        val program = FormalKernel.code("LET local = false IN IF local THEN false ELSE (unknown OR true)")
        assertEquals("true", program.value)
        assertTrue("B0-INTERPRET" in program.mechanisms)
        assertEquals("8", FormalKernel.code("IF true THEN 8 ELSE 3").value)
    }

    @Test
    fun typedCodeSharesExactArithmeticAndRejectsUnsupportedTokens() {
        assertEquals("3", FormalKernel.code("LET x = 5 IN x - 2").value)
        assertEquals("REJECTED", FormalKernel.code("exec(\"echo blocked\")").status)
        assertEquals("conditional_type_mismatch", FormalKernel.code("IF true THEN 8 ELSE false").reason)
        assertEquals("expected_truth", FormalKernel.logic("5 - 2").reason)
        assertEquals("6", FormalKernel.code("IF true THEN 2 * 3 ELSE (1 / 0)").value)
        assertEquals("false", FormalKernel.code("false AND (1 / 0 == 2)").value)
        assertEquals("RESOURCE_LIMIT", FormalKernel.code("(".repeat(60) + "true" + ")".repeat(60)).status)
    }

    @Test
    fun compositionControlGrammarIsBoundedAndReplaysHistoricalSearch() {
        val composer = CapabilityComposer()
        val request = ComposeRequest(
            mapOf("a" to CapType.Bool3, "b" to CapType.Bool3), CapType.Bool3,
            listOf(CapValue.Bool(false)), budget = ComposeBudget(maxDepth = 3, maxCandidates = 512),
        )
        val historical = composer.compose(request)
        assertFalse(historical.candidates.any { it.body is Expr.If || it.body is Expr.Let })
        val enabled = composer.compose(request.copy(budget = request.budget.copy(maxControlAttempts = 32)))
        assertTrue(enabled.controlAttempts in 1..32)
        assertTrue(enabled.candidates.any { it.body is Expr.If })
        val binding = enabled.candidates.first { it.body is Expr.Let }.body
        binding as Expr.Let
        val expression = binding.body as Expr.If
        val legacyBody = expression.copy(whenTrue = binding.value)
        val evaluator = CapabilityInterpreter(InMemoryResolver())
        val args = mapOf("a" to EvalResult.Known(CapValue.Bool(false)), "b" to EvalResult.Unknown("missing"))
        val compare = CapabilityDefinition("legacy-check", 1, request.inputs, request.output, legacyBody)
        assertEquals(evaluator.execute(compare, args), evaluator.execute(compare.copy(body = binding), args))
    }

    @Test
    fun finiteInductionConsumesPinnedVersionsAndPreservesRevocation() {
        val db = Files.createTempDirectory("oa-fusion-kernel-").resolve("capabilities.sqlite")
        LearnedKernel(db).use { kernel ->
            val exercise = kernel.boundedLearningExercise()
            assertEquals("PROPOSED", exercise.proposed.status)
            assertEquals(18, exercise.proposed.generated)
            assertEquals(1, exercise.proposed.equivalenceClasses)
            assertEquals("ACTIVE", exercise.activated.status)
            assertEquals(4, exercise.activated.verified)
            assertEquals("true", exercise.consumed.value)
            assertEquals(exercise.proposed.contentHash, exercise.consumed.capabilityHash)
            assertEquals("REVOKED", exercise.revoked.status)
            assertEquals("revoked", exercise.rejectedAfterRevocation.reason)
            assertEquals(2, exercise.restored.version)
            assertEquals(exercise.consumed.value, exercise.consumedAfterRestore.value)
            assertEquals(
                listOf("proposed", "verified", "activated", "revoked", "proposed", "verified", "activated"),
                exercise.events.map { it.kind },
            )
            assertEquals(7L, kernel.snapshot().outboxSequence)
            assertEquals(setOf("bounded-rule" to 2), kernel.snapshot().active.keys)
        }
        LearnedKernel(db).use { reopened ->
            assertEquals("revoked", reopened.call("bounded-rule", 1, emptyMap()).reason)
            assertEquals("capability_pin_mismatch", reopened.call("bounded-rule", 2, emptyMap(), "wrong").reason)
            assertEquals("UNKNOWN", reopened.call("bounded-rule", 2, emptyMap()).status)
        }
    }

    @Test
    fun applicationIdentityProtectsExistingHistoryFile() {
        val db = Files.createTempDirectory("oa-fusion-legacy-").resolve("history.sqlite")
        DriverManager.getConnection("jdbc:sqlite:" + db).use { connection ->
            connection.createStatement().use { it.execute("CREATE TABLE historical (value TEXT)") }
        }
        val before = Files.readAllBytes(db).toList()
        assertFails { LearnedKernel(db).close() }
        assertEquals(before, Files.readAllBytes(db).toList())
    }

    @Test
    fun underdeterminedHypothesesSuggestANewAssignmentInsteadOfActivating() {
        val db = Files.createTempDirectory("oa-fusion-query-").resolve("capabilities.sqlite")
        LearnedKernel(db).use { kernel ->
            val schema = mapOf("x" to listOf("0", "1"), "y" to listOf("0", "1"))
            val positive = LearningExample("case-one", mapOf("x" to "1", "y" to "1"), true)
            val result = kernel.propose("rule", 1, schema, listOf(positive))
            assertEquals("UNKNOWN", result.status)
            assertEquals("ambiguous_hypotheses", result.reason)
            assertTrue(result.equivalenceClasses > 1)
            assertNotEquals(positive.fields, result.suggestion)
            assertEquals(0, kernel.outbox().size)
        }
    }
}

