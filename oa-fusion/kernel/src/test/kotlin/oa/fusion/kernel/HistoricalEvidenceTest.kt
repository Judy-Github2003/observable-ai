// Codex, 2026-12-04. Exercise EL/EBP admissions and verify E3/SD over actual SQLite activation and revocation.
package oa.fusion.kernel

import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityActivationService
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityVerificationService
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.SqliteCapabilityRegistry
import logic.capability.TrustedSuiteRegistry
import logic.capability.TrustedVerificationSuite
import logic.capability.VerificationCase

class HistoricalEvidenceTest {
    @Test
    fun activePinSupportsVerifiedExecutionAndReconstructedSdMacro() {
        val folder = Files.createTempDirectory("oa-fusion-01r-evidence-")
        val path = folder.resolve("capabilities.sqlite")
        val values = listOf("cold", "warm", "dry", "wet")
        val (left, right) = SqliteCapabilityRegistry(path, fusionState = true).use { registry ->
            fun start(id: String, target: String): DiscoverableRule {
                val definition = CapabilityDefinition(
                    id, 1, mapOf("state" to CapType.Str), CapType.Bool3,
                    Expr.Eq(Expr.Arg("state", CapType.Str), Expr.Const(CapValue.Str(target))),
                )
                val provenance = """{"schema":{"state":["cold","warm","dry","wet"]},"training_assignments":[],"acquisition_method":"test_gate","rule":"test","purpose":"$target"}"""
                assertTrue(registry.propose(definition, provenance).ok)
                val suite = TrustedVerificationSuite.create(
                    "$id.suite", 1,
                    values.map { state ->
                        VerificationCase(state, mapOf("state" to CapValue.Str(state)),
                            EvalResult.Known(CapValue.Bool(state == target)))
                    },
                )
                val suites = TrustedSuiteRegistry()
                suites.register(suite)
                val run = CapabilityVerificationService(registry, suites).verify(id, 1, suite.suiteId, suite.suiteVersion)
                assertTrue(run.recorded)
                assertTrue(CapabilityActivationService(registry, suites).activate(id, 1, requireNotNull(run.runId)).ok)
                return DiscoverableRule(id, 1, definition.contentHash(), mapOf("state" to values), "test_gate")
            }
            start("temperature.cold", "cold") to start("temperature.warm", "warm")
        }
        val input = mapOf("state" to "cold")
        val evidence = assertNotNull(HistoricalExecutionEvidence.issue(path, left, input))
        assertEquals(left.contentHash, evidence.capabilityHash)
        assertEquals(64, evidence.inputDigest.length)
        assertNull(HistoricalExecutionEvidence.issue(path, left.copy(contentHash = "bad"), input))
        assertNull(HistoricalExecutionEvidence.issue(path, right, input))

        val structure = HistoricalStructuralLearning.use(path, listOf(left, right), left, input)
        assertEquals("KNOWN", structure.status)
        assertEquals(true, structure.value)
        assertEquals(64, structure.patternHash.length)
        assertEquals(2, structure.evidence.size)
        assertFalse(HistoricalStructuralLearning.use(path, listOf(left, right), right, input).value ?: true)

        LearnedKernel(path).use { kernel ->
            val selected = kernel.discover("cold").candidates.single()
            assertEquals(left, selected)
            assertEquals(true, kernel.tryStructural(selected, input)?.value)
            assertNull(kernel.tryStructural(selected, mapOf("state" to "foreign")))
            assertEquals("REVOKED", kernel.revoke(left.id, 1, "test", "positive evidence").status)
            assertNull(kernel.tryStructural(selected, input))
        }
        assertNull(HistoricalExecutionEvidence.issue(path, left, input))
        assertEquals("source_inactive_or_unpinned", HistoricalStructuralLearning.use(path, listOf(left, right), right, input).reason)
    }

    @Test
    fun teacherManifestAndObservedFailureKeepEvidenceRoles() {
        val manifest = TeachingManifest(
            "lesson.scope", 1, "Synthetic Teacher", "teacher_authored", "MIT", "a".repeat(64),
            schema = mapOf("permission" to listOf("yes", "no")), dependencies = mapOf("lesson.base" to "b".repeat(64)),
            contrast = listOf(LearningExample("p", mapOf("permission" to "yes"), true), LearningExample("n", mapOf("permission" to "no"), false)),
            variants = listOf(LearningExample("v", mapOf("permission" to "yes"), false)),
        )
        fun candidate(values: Map<String, String>) = values.getValue("permission") == "yes"
        val active = mapOf("lesson.base" to "b".repeat(64))
        val missing = HistoricalTeaching.admit(TeachingEdition.T2, manifest, emptyMap(), ::candidate)
        assertEquals("DEFERRED_DEPENDENCY", missing.status)

        val admitted = HistoricalTeaching.admit(TeachingEdition.T2, manifest, active, ::candidate)
        assertEquals("ADMITTED", admitted.status)
        assertEquals("Synthetic Teacher", admitted.author)
        assertEquals(2, admitted.checked)
        assertEquals(64, admitted.manifestHash.length)
        val variant = HistoricalTeaching.admit(TeachingEdition.T3, manifest, active, ::candidate)
        assertEquals("REJECTED_CONTRAST", variant.status)
        assertEquals(listOf("v"), variant.failedExamples)

        assertEquals("OBSERVE_STAGE",
            HistoricalEbp.route("FEEDBACK", true, false, true, true).destination)
        assertEquals("DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE",
            HistoricalEbp.route("FEEDBACK", true, false, false, true, refs = listOf("miss-1")).destination)
        assertEquals("TEACH_CANDIDATE_OR_CONTRACT",
            HistoricalEbp.route("FEEDBACK", true, false, true, true, refs = listOf("miss-1")).destination)
        assertEquals("REVIEW_FEATURE_REPRESENTATION",
            HistoricalEbp.route("FEEDBACK", true, true, true, true, collision = true, refs = listOf("hit-1")).destination)
    }
}
