// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P3 (A8) test suite:
// Verifies semantic-aware 2-level recursive composition (C = A + B, E = C + D), heterogeneous signatures,
// type-identical semantic distractor rejection, competing semantic conservative refusal,
// genuine 2-level interpreter parent consumption, transitive ancestor A revocation propagation,
// explicit versioned rebinding (C v2, E v2), SQLite reopen persistence, and zero false lifecycle events on failures.
package oa.fusion.kernel

import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityDefinition
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.VerificationCase
import oa.fusion.contract.CapabilityLifecycleEvent
import oa.fusion.contract.CapabilityLifecycleKind
import oa.fusion.contract.CapabilityLifecyclePublisher
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class RecursiveCompositionTest {

    @Test
    fun recursiveTwoLevelCompositionWithSemanticDistractorsAndTransitiveRevocation() {
        val site = Files.createTempDirectory("oa-fusion-02-p3-chain1-")
        val events = mutableListOf<CapabilityLifecycleEvent>()
        val publisher = CapabilityLifecyclePublisher { events += it }

        fun i64(v: Long) = CapValue.I64(v)
        fun str(v: String) = CapValue.Str(v)
        fun bool(v: Boolean) = CapValue.Bool(v)
        fun known(v: CapValue) = EvalResult.Known(v)

        // Chain 1 (Thermal):
        // A: Int64[raw_temp, celsius] -> Int64[calibrated_temp, celsius]  (maps 80->85, 60->65, else->40)
        val leafA = CapabilityDefinition(
            "thermal-calibrate", 1,
            mapOf("raw" to CapType.Int64), CapType.Int64,
            Expr.If(
                Expr.Eq(Expr.Arg("raw", CapType.Int64), Expr.Const(i64(80))),
                Expr.Const(i64(85)),
                Expr.If(
                    Expr.Eq(Expr.Arg("raw", CapType.Int64), Expr.Const(i64(60))),
                    Expr.Const(i64(65)),
                    Expr.Const(i64(40)),
                ),
            ),
        )
        val semA = TypedSemanticProfile(
            inputs = mapOf("raw" to SlotSemantics("raw_temp", "celsius", "thermal")),
            output = SlotSemantics("calibrated_temp", "celsius", "thermal"),
        )
        val casesA = listOf(80L to 85L, 60L to 65L, 20L to 40L, 10L to 40L).mapIndexed { i, (x, y) ->
            VerificationCase("a-$i", mapOf("raw" to i64(x)), known(i64(y)))
        }

        // B: Int64[calibrated_temp, celsius] -> String[thermal_band]
        val leafB = CapabilityDefinition(
            "thermal-classify", 1,
            mapOf("cal" to CapType.Int64), CapType.Str,
            Expr.If(
                Expr.Eq(Expr.Arg("cal", CapType.Int64), Expr.Const(i64(85))),
                Expr.Const(str("critical")),
                Expr.Const(str("normal")),
            ),
        )
        val semB = TypedSemanticProfile(
            inputs = mapOf("cal" to SlotSemantics("calibrated_temp", "celsius", "thermal")),
            output = SlotSemantics("thermal_band", "category", "thermal"),
        )
        val casesB = listOf(85L to "critical", 65L to "normal", 40L to "normal", 0L to "normal").mapIndexed { i, (x, y) ->
            VerificationCase("b-$i", mapOf("cal" to i64(x)), known(str(y)))
        }

        // D: (String[thermal_band], Bool3[armed]) -> Bool3[alarm_decision] (heterogeneous 2-arg signature!)
        val leafD = CapabilityDefinition(
            "thermal-dispatch", 1,
            mapOf("band" to CapType.Str, "armed" to CapType.Bool3), CapType.Bool3,
            Expr.And(
                Expr.Eq(Expr.Arg("band", CapType.Str), Expr.Const(str("critical"))),
                Expr.Arg("armed", CapType.Bool3),
            ),
        )
        val semD = TypedSemanticProfile(
            inputs = mapOf(
                "band" to SlotSemantics("thermal_band", "category", "thermal"),
                "armed" to SlotSemantics("override_armed", "flag", "thermal"),
            ),
            output = SlotSemantics("alarm_decision", "flag", "thermal"),
        )
        val casesD = listOf(
            Triple("critical", true, true),
            Triple("critical", false, false),
            Triple("normal", true, false),
            Triple("normal", false, false),
        ).mapIndexed { i, (b, a, out) ->
            VerificationCase("d-$i", mapOf("band" to str(b), "armed" to bool(a)), known(bool(out)))
        }

        // Type-identical semantic DISTRACTORS in same registry: Int64[kpa] -> Int64[kpa] and Int64[kpa] -> String[pressure_band]
        val distA = CapabilityDefinition(
            "pressure-calibrate", 1,
            mapOf("raw" to CapType.Int64), CapType.Int64,
            Expr.If(Expr.Eq(Expr.Arg("raw", CapType.Int64), Expr.Const(i64(80))), Expr.Const(i64(999)), Expr.Const(i64(100))),
        )
        val semDistA = TypedSemanticProfile(
            inputs = mapOf("raw" to SlotSemantics("raw_pressure", "kpa", "pressure")),
            output = SlotSemantics("calibrated_pressure", "kpa", "pressure"),
        )
        val casesDistA = listOf(80L to 999L, 60L to 100L, 10L to 100L, 5L to 100L).mapIndexed { i, (x, y) ->
            VerificationCase("da-$i", mapOf("raw" to i64(x)), known(i64(y)))
        }

        val distB = CapabilityDefinition(
            "pressure-classify", 1,
            mapOf("cal" to CapType.Int64), CapType.Str,
            Expr.If(Expr.Eq(Expr.Arg("cal", CapType.Int64), Expr.Const(i64(999))), Expr.Const(str("burst")), Expr.Const(str("safe"))),
        )
        val semDistB = TypedSemanticProfile(
            inputs = mapOf("cal" to SlotSemantics("calibrated_pressure", "kpa", "pressure")),
            output = SlotSemantics("pressure_band", "category", "pressure"),
        )
        val casesDistB = listOf(999L to "burst", 100L to "safe", 50L to "safe", 0L to "safe").mapIndexed { i, (x, y) ->
            VerificationCase("db-$i", mapOf("cal" to i64(x)), known(str(y)))
        }

        val goalC = TypedSemanticProfile(
            inputs = mapOf("raw" to SlotSemantics("raw_temp", "celsius", "thermal")),
            output = SlotSemantics("thermal_band", "category", "thermal"),
        )
        val goalE = TypedSemanticProfile(
            inputs = mapOf(
                "raw" to SlotSemantics("raw_temp", "celsius", "thermal"),
                "armed" to SlotSemantics("override_armed", "flag", "thermal"),
            ),
            output = SlotSemantics("alarm_decision", "flag", "thermal"),
        )
        val cCheckInputs = listOf(80L, 60L, 20L, 15L).map { mapOf("raw" to i64(it)) }
        val eCheckInputs = listOf(
            mapOf("raw" to i64(80), "armed" to bool(true)),
            mapOf("raw" to i64(80), "armed" to bool(false)),
            mapOf("raw" to i64(60), "armed" to bool(true)),
            mapOf("raw" to i64(20), "armed" to bool(false)),
        )

        val dbPath = site.resolve("recursive.sqlite")
        try {
            LearnedKernel(dbPath, publisher).use { kernel ->
                assertEquals("ACTIVE", kernel.teachTyped(leafA, casesA, null, semA).status)
                assertEquals("ACTIVE", kernel.teachTyped(leafB, casesB, null, semB).status)
                assertEquals("ACTIVE", kernel.teachTyped(leafD, casesD, null, semD).status)
                assertEquals("ACTIVE", kernel.teachTyped(distA, casesDistA, null, semDistA).status)
                assertEquals("ACTIVE", kernel.teachTyped(distB, casesDistB, null, semDistB).status)
                assertEquals(5, events.size)

                // Level 1: Autonomous discovery of C = A + B despite type-identical pressure distractors!
                val cAuto = kernel.composeGoal("thermalBand", mapOf("raw" to i64(80)), CapType.Str, goalC)
                assertEquals("OK", cAuto.status, cAuto.reason)
                assertEquals("AUTONOMOUS", cAuto.mode)
                assertEquals(str("critical"), cAuto.value)
                assertEquals(listOf("thermal-calibrate", "thermal-classify"), cAuto.parents.map { it.pin.id })
                assertEquals(1, cAuto.compositionDepth)

                // Persist C v1 (independent parent equivalence witness, zero oracle labels)
                val cPersisted = kernel.persistComposition(
                    "thermal-band-c", 1, "thermalBand", mapOf("raw" to i64(80)), CapType.Str, cCheckInputs, goalC,
                )
                assertEquals("ACTIVE", cPersisted.status, cPersisted.reason)
                assertEquals(6, events.size)
                assertEquals(listOf("thermal-calibrate", "thermal-classify"), events.last().parentPins.map { it.id })

                // Level 2: Autonomous recursive discovery of E = C + D reusing persisted C v1 as first-class parent!
                val eAuto = kernel.composeGoal(
                    "thermalAlarm",
                    mapOf("raw" to i64(80), "armed" to bool(true)),
                    CapType.Bool3,
                    goalE,
                )
                assertEquals("OK", eAuto.status, eAuto.reason)
                assertEquals("AUTONOMOUS", eAuto.mode)
                assertEquals(bool(true), eAuto.value)
                assertEquals(2, eAuto.compositionDepth)
                // Verify ALL 4 real completed interpreter parent calls: A (d=2), B (d=2), C (d=1), D (d=1)!
                assertEquals(
                    listOf("thermal-calibrate", "thermal-classify", "thermal-band-c", "thermal-dispatch"),
                    eAuto.parents.map { it.pin.id },
                )
                assertEquals(listOf(2, 2, 1, 1), eAuto.parents.map { it.depth })
                assertEquals(bool(false), kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(false)), CapType.Bool3, goalE).value)
                assertEquals(bool(false), kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(60), "armed" to bool(true)), CapType.Bool3, goalE).value)

                // Persist E v1 pinned to (C@1, D@1)
                val ePersisted = kernel.persistComposition(
                    "thermal-alarm-e", 1, "thermalAlarm",
                    mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, eCheckInputs, goalE,
                )
                assertEquals("ACTIVE", ePersisted.status, ePersisted.reason)
                assertEquals(listOf("thermal-band-c", "thermal-dispatch"), kernel.readDependencies("thermal-alarm-e", 1).map { it.id })

                val eRun = kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, goalE)
                assertEquals("PERSISTED", eRun.mode)
                assertEquals(bool(true), eRun.value)

                // Negative test: failed revoke must NOT publish any lifecycle event!
                val countBeforeBadRevoke = events.size
                assertEquals("REJECTED", kernel.revoke("does-not-exist", 1, "bad", "0".repeat(64)).status)
                assertEquals(countBeforeBadRevoke, events.size)

                // Transitive Ancestor Revocation: revoke root A v1 -> BOTH C v1 AND E v1 MUST BE BLOCKED!
                assertEquals("REVOKED", kernel.revoke("thermal-calibrate", 1, "calibration_fault", "a".repeat(64)).status)
                assertEquals(CapabilityLifecycleKind.REVOKED, events.last().kind)
                assertEquals("dependency_revoked", kernel.composeGoal("thermalBand", mapOf("raw" to i64(80)), CapType.Str, goalC).reason)
                assertEquals("dependency_revoked", kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, goalE).reason)

                // Restoring A v2 must NOT silently un-block C v1 or E v1!
                val aV2 = kernel.restoreTyped("thermal-calibrate", 1, 2, casesA)
                assertEquals("ACTIVE", aV2.status, aV2.reason)
                assertEquals(CapabilityLifecycleKind.RESTORED, events.last().kind)
                assertEquals("dependency_revoked", kernel.composeGoal("thermalBand", mapOf("raw" to i64(80)), CapType.Str, goalC).reason)
                assertEquals("dependency_revoked", kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, goalE).reason)

                // Explicit rebinding of C v2 (to A@2 + B@1) restores C, while E v1 STILL stays blocked!
                val cV2 = kernel.persistComposition("thermal-band-c", 2, "thermalBand", mapOf("raw" to i64(80)), CapType.Str, cCheckInputs, goalC)
                assertEquals("ACTIVE", cV2.status, cV2.reason)
                assertEquals("OK", kernel.composeGoal("thermalBand", mapOf("raw" to i64(80)), CapType.Str, goalC).status)
                assertEquals("dependency_revoked", kernel.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, goalE).reason)

                // Explicit rebinding of E v2 (to C@2 + D@1) restores legal 2-level execution!
                val eV2 = kernel.persistComposition("thermal-alarm-e", 2, "thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, eCheckInputs, goalE)
                assertEquals("ACTIVE", eV2.status, eV2.reason)
            }

            // Reopen fresh SQLite connection: E v2 persists with exact pins (A@2, B@1, C@2, D@1)
            LearnedKernel(dbPath).use { reopened ->
                val res = reopened.composeGoal("thermalAlarm", mapOf("raw" to i64(80), "armed" to bool(true)), CapType.Bool3, goalE)
                assertEquals("OK", res.status, res.reason)
                assertEquals("PERSISTED", res.mode)
                assertEquals(bool(true), res.value)
                assertEquals(listOf(2, 1, 2, 1), res.parents.map { it.pin.version })
            }
        } finally {
            site.toFile().deleteRecursively()
        }
    }

    @Test
    fun competingIdenticalSemanticCandidatesAreConservativelyRejected() {
        val site = Files.createTempDirectory("oa-fusion-02-p3-ambig-")
        val sem1 = TypedSemanticProfile(
            inputs = mapOf("x" to SlotSemantics("metric", "count", "ops")),
            output = SlotSemantics("score", "count", "ops"),
        )
        val sem2 = TypedSemanticProfile(
            inputs = mapOf("s" to SlotSemantics("score", "count", "ops")),
            output = SlotSemantics("ok", "flag", "ops"),
        )
        val a1 = CapabilityDefinition(
            "dup-a1", 1, mapOf("x" to CapType.Int64), CapType.Int64,
            Expr.If(Expr.Eq(Expr.Arg("x", CapType.Int64), Expr.Const(CapValue.I64(1))), Expr.Const(CapValue.I64(1)), Expr.Const(CapValue.I64(0))),
        )
        val a2 = CapabilityDefinition(
            "dup-a2", 1, mapOf("x" to CapType.Int64), CapType.Int64,
            Expr.If(Expr.Eq(Expr.Arg("x", CapType.Int64), Expr.Const(CapValue.I64(1))), Expr.Const(CapValue.I64(2)), Expr.Const(CapValue.I64(0))),
        )
        val b = CapabilityDefinition("dup-b", 1, mapOf("s" to CapType.Int64), CapType.Bool3, Expr.Eq(Expr.Arg("s", CapType.Int64), Expr.Const(CapValue.I64(1))))
        val cA1 = (1L..4L).map { VerificationCase("a1-$it", mapOf("x" to CapValue.I64(it)), EvalResult.Known(CapValue.I64(if (it == 1L) 1L else 0L))) }
        val cA2 = (1L..4L).map { VerificationCase("a2-$it", mapOf("x" to CapValue.I64(it)), EvalResult.Known(CapValue.I64(if (it == 1L) 2L else 0L))) }
        val cB = (1L..4L).map { VerificationCase("b-$it", mapOf("s" to CapValue.I64(it)), EvalResult.Known(CapValue.Bool(it == 1L))) }
        try {
            LearnedKernel(site.resolve("ambig.sqlite")).use { kernel ->
                assertEquals("ACTIVE", kernel.teachTyped(a1, cA1, null, sem1).status)
                assertEquals("ACTIVE", kernel.teachTyped(a2, cA2, null, sem1).status)
                assertEquals("ACTIVE", kernel.teachTyped(b, cB, null, sem2).status)
                val goalSem = TypedSemanticProfile(
                    inputs = mapOf("x" to SlotSemantics("metric", "count", "ops")),
                    output = SlotSemantics("ok", "flag", "ops"),
                )
                val res = kernel.composeGoal("ambigCheck", mapOf("x" to CapValue.I64(1)), CapType.Bool3, goalSem)
                assertEquals("UNRESOLVED", res.status)
                assertEquals("COMPETING_TYPED_COMPOSITIONS", res.reason)
                assertTrue(res.generated >= 2)
            }
        } finally {
            site.toFile().deleteRecursively()
        }
    }
}
