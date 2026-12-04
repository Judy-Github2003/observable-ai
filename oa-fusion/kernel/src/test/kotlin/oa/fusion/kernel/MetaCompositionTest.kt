// Codex, 2026-12-04. Development-only check of X10's ordinary typed route and version lifecycle.
package oa.fusion.kernel

import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityDefinition
import logic.capability.DependencyPin
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.VerificationCase

class MetaCompositionTest {
    @Test
    fun discoversExecutesPersistsAndRestoresExactParentVersions() {
        val site = Files.createTempDirectory("oa-x10-dev-")
        fun sample(n: Long) = mapOf("reading" to CapValue.I64(n))
        fun token(name: String) = CapValue.Str(name)
        fun known(value: CapValue) = EvalResult.Known(value)
        val A = CapabilityDefinition("fixture-a", 1, mapOf("reading" to CapType.Int64), CapType.Str,
            Expr.If(Expr.Eq(Expr.Arg("reading", CapType.Int64), Expr.Const(CapValue.I64(7))),
                Expr.Const(token("amber")), Expr.Const(token("clear"))))
        val B = CapabilityDefinition("fixture-b", 1, mapOf("label" to CapType.Str), CapType.Bool3,
            Expr.Eq(Expr.Arg("label", CapType.Str), Expr.Const(token("amber"))))
        val aCases = listOf(7L, 1L, 3L, 5L).mapIndexed { index, point ->
            VerificationCase("up-" + index, sample(point), known(token(if (point == 7L) "amber" else "clear")))
        }
        val bCases = listOf("amber", "clear", "neutral", "unused").mapIndexed { index, key ->
            VerificationCase("down-" + index, mapOf("label" to token(key)), known(CapValue.Bool(key == "amber")))
        }
        val goal = "authorize"
        val input = sample(7)
        val output = CapType.Bool3
        val checkInputs = listOf(7L, 2L, 4L, 6L).map(::sample)
        try {
            LearnedKernel(site.resolve("candidate.sqlite")).use { kernel ->
                assertEquals("NO_COMPOSITION", kernel.composeGoal(goal, input, output).reason)
                val a = kernel.teachTyped(A, aCases)
                assertEquals("ACTIVE", a.status, a.reason)
                assertEquals("NO_COMPOSITION", kernel.composeGoal(goal, input, output).reason)
                val b = kernel.teachTyped(B, bCases)
                assertEquals("ACTIVE", b.status, b.reason)
                val found = kernel.composeGoal(goal, input, output)
                assertEquals("OK", found.status, found.reason)
                assertEquals("AUTONOMOUS", found.mode)
                assertEquals(CapValue.Bool(true), found.value)
                assertEquals(listOf("fixture-a", "fixture-b"), found.parents.map { it.pin.id })
                assertEquals(found.parents[0].value, found.parents[1].arguments[found.bridgedArgument])
                assertEquals(CapValue.Bool(false), kernel.composeGoal(goal, sample(902), output).value)
                val reference = kernel.executeManualComposition(goal, input, output,
                    DependencyPin(a.id, a.version, a.contentHash), DependencyPin(b.id, b.version, b.contentHash))
                assertEquals("MANUAL_REFERENCE", reference.mode)
                assertEquals(found.planId, reference.planId)
                val stored = kernel.persistComposition("fixture-derived", 1, goal, input, output, checkInputs)
                assertEquals("ACTIVE", stored.status, stored.reason)
                assertEquals("PERSISTED", kernel.composeGoal(goal, input, output).mode)
                assertEquals("INCOMPATIBLE_TYPED_GOAL", kernel.composeGoal(goal, mapOf("reading" to token("7")), output).reason)
                assertEquals("REVOKED", kernel.revoke(A.id, 1, "dev-check", "explicit-revocation").status)
                assertEquals("dependency_revoked", kernel.composeGoal(goal, input, output).reason)
                val restored = kernel.restoreTyped(A.id, 1, 2, aCases)
                assertEquals("ACTIVE", restored.status, restored.reason)
                assertEquals("dependency_revoked", kernel.composeGoal(goal, input, output).reason)
                val rebound = kernel.persistComposition("fixture-derived", 2, goal, input, output, checkInputs)
                assertEquals("ACTIVE", rebound.status, rebound.reason)
            }
            LearnedKernel(site.resolve("candidate.sqlite")).use { kernel ->
                val afterReopen = kernel.composeGoal(goal, input, output)
                assertEquals("PERSISTED", afterReopen.mode)
                assertEquals(CapValue.Bool(true), afterReopen.value)
                assertEquals(listOf(2, 1), afterReopen.parents.map { it.pin.version })
            }
        } finally {
            site.toFile().deleteRecursively()
        }
    }
}
