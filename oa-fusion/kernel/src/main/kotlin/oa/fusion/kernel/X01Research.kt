// Codex, 2026-12-04. Route bounded ABDMNV concepts through the historical X01 compiler and trusted B0 execution.
package oa.fusion.kernel

import java.nio.file.Files
import java.nio.file.Path
import logic.capability.CapabilityActivationService
import logic.capability.CapabilityExecutionService
import logic.capability.CapabilityVerificationService
import logic.capability.EvalResult
import logic.capability.SqliteCapabilityRegistry
import logic.capability.TrustedSuiteRegistry
import logic.capability.TrustedVerificationSuite
import logic.capability.VerificationCase
import logic.capability.VerificationSource
import logic.capability.CapValue
import logic.x01.X01ConceptBridge
import logic.x01.X01Reject
import observable.ai.abdmnv.m1.CombinedConceptVersionStore
import observable.ai.abdmnv.m1.CombinedEvidenceLedger
import observable.ai.abdmnv.m1.Evidence
import observable.ai.abdmnv.m1.MinimalCategoryStudent
import observable.ai.abdmnv.m1.Sort
import observable.ai.abdmnv.m1.StudentView
import observable.ai.abdmnv.m1.TrainingLabel
import observable.ai.abdmnv.m1.TypedValue
import observable.ai.abdmnv.m1.ValueResult

data class X01Example(val objectId: String, val observed: String, val expected: Boolean)

data class X01Request(
    val world: String,
    val attribute: String,
    val training: List<X01Example>,
    val validation: List<X01Example>,
    val probeId: String,
    val probeValue: String?,
)

object X01Research {
    private val safeId = Regex("[A-Za-z][A-Za-z0-9_-]{0,47}")
    private val sources = listOf(
        "b9c1c820885a68ef0c29a8d9813219232841ac99:src/main/kotlin/observable/ai/abdmnv/m1/StudentPrototype.kt",
        "b9c1c820885a68ef0c29a8d9813219232841ac99:src/main/kotlin/logic/x01/X01ConceptBridge.kt",
    )

    fun demonstrate(dbPath: Path, disabled: Set<String> = emptySet()): ResearchResult = execute(
        X01Request(
            "synthetic-palette", "color",
            listOf(X01Example("training-a", "red", true), X01Example("training-b", "blue", false),
                X01Example("training-c", "green", false), X01Example("training-d", "yellow", false)),
            listOf(X01Example("validation-a", "red", true), X01Example("validation-b", "violet", false),
                X01Example("validation-c", "white", false), X01Example("validation-d", "brown", false)),
            "unseen-object", "red",
        ),
        dbPath, disabled,
    )

    fun execute(request: X01Request, dbPath: Path, disabled: Set<String> = emptySet()): ResearchResult {
        val candidateInputs = request.training + request.validation
        val ids = candidateInputs.map(X01Example::objectId) + request.probeId
        if (request.training.size !in 1..32 || request.validation.size !in 4..32 ||
            ids.distinct().size != ids.size || (ids + request.world + request.attribute).any { !safeId.matches(it) } ||
            candidateInputs.any { it.observed.length !in 1..64 } ||
            (request.probeValue != null && request.probeValue.length !in 1..64)
        ) return rejected("invalid_x01_scope_or_budget")
        if ("ABDMNV-VIEW" in disabled) return missing("representation_disabled")
        val sorts = mapOf(request.attribute to Sort.Enum("scoped-values"))
        fun observation(id: String, raw: String?) = Evidence(
            "ev-" + id, request.world, id, 1, 1, "local-x01", "PUBLIC_QUERY", "HOST_PROVIDED",
            mapOf(request.attribute to if (raw == null) ValueResult.Unknown("unobserved")
                else ValueResult.Known(TypedValue.EnumSymbol(raw, "scoped-values"))),
            false,
        )
        fun view(rows: List<Evidence>) =
            StudentView(request.world, 1, rows.map(Evidence::objectId), sorts, emptySet(), rows.associateBy(Evidence::objectId))
        val trainingObservations = request.training.map { observation(it.objectId, it.observed) }
        val trainingView = view(trainingObservations)
        val induction = MinimalCategoryStudent().learn(trainingView, request.training.map { TrainingLabel(it.objectId, it.expected) })
        val evidence = linkedMapOf(
            "source_status" to induction.status, "source_candidates" to induction.evaluatedCandidates.toString(),
            "source_survivors" to induction.survivingCandidates.toString(),
        )
        val concept = induction.concept ?: return missing("underidentified_concept", evidence, setOf("ABDMNV-VIEW"))
        if ("X01-COMPILE" in disabled) return missing("bridge_disabled", evidence, setOf("ABDMNV-VIEW"))

        val store = CombinedConceptVersionStore()
        val sourceLedger = CombinedEvidenceLedger()
        check(trainingObservations.all { sourceLedger.record(it) == "OK" })
        if (store.propose(concept) != concept.ref.hash || store.activate(concept.ref) != "OK") {
            return missing("source_activation_refused", evidence, setOf("ABDMNV-VIEW"))
        }
        val bridge = X01ConceptBridge(store, sourceLedger)
        try {
            val candidate = bridge.compile(concept.ref, trainingView)
            evidence["m1_hash"] = concept.ref.hash
            evidence["b0_hash"] = candidate.b0ContentHash
            evidence["b0_id"] = candidate.definition.id
            evidence["candidate_trust"] = "UNVERIFIED_BY_B0"
            evidence["source_evidence_count"] = candidate.evidenceIds.size.toString()
            val represented = setOf("ABDMNV-VIEW", "X01-COMPILE")
            if (setOf("B0-REG", "B0-IR", "B0-INTERPRET").any { it in disabled }) {
                return missing("consumer_disabled", evidence, represented)
            }
            val validationObservations = request.validation.map { observation(it.objectId, it.observed) }
            val probe = observation(request.probeId, request.probeValue)
            // Labels for validation are never supplied to the M1 learner or candidate materializer.
            val evaluationView = view(validationObservations + probe)
            val suite = TrustedVerificationSuite.create("x01-" + candidate.definition.id, 1, request.validation.map {
                val known = bridge.materialize(candidate, evaluationView, it.objectId).mapValues { (_, value) ->
                    (value as EvalResult.Known).value
                }
                VerificationCase(it.objectId, known, EvalResult.Known(CapValue.Bool(it.expected)))
            })
            val suites = TrustedSuiteRegistry()
            suites.register(suite, VerificationSource.IMPLEMENTER_RUN)
            val path = dbPath.toAbsolutePath().normalize()
            Files.createDirectories(path.parent)
            SqliteCapabilityRegistry(path, fusionState = true).use { registry ->
                val def = candidate.definition
                val proposal = registry.propose(def, candidate.provenanceJson)
                if (!proposal.ok) return missing(proposal.code ?: "b0_proposal_refused", evidence, represented)
                val verified = CapabilityVerificationService(registry, suites).verify(def.id, def.version, suite.suiteId, suite.suiteVersion)
                evidence["holdout_cases"] = verified.outcome.caseCount.toString()
                evidence["holdout_passed"] = verified.outcome.passedCount.toString()
                evidence["holdout_digest"] = suite.suiteHash
                val verificationId = verified.runId
                if (!verified.outcome.ok || verificationId == null) {
                    return missing(verified.outcome.code ?: "b0_verification_refused", evidence, represented)
                }
                val activated = CapabilityActivationService(registry, suites).activate(def.id, def.version, verificationId)
                if (!activated.ok) return missing(activated.code ?: "b0_activation_refused", evidence, represented)
                evidence["activation_id"] = activated.activationId.orEmpty()
                val args = bridge.materialize(candidate, evaluationView, request.probeId)
                val outcome = CapabilityExecutionService(registry).executeActive(def.id, def.version, args)
                val result = outcome.result ?: return missing(outcome.code ?: "b0_execution_refused", evidence, represented)
                val reached = represented + setOf("B0-REG", "B0-IR", "B0-INTERPRET")
                val wire = FormalKernel.wire(result, reached).copy(capabilityHash = candidate.b0ContentHash)
                return ResearchResult(wire, evidence, reached, sources)
            }
        } catch (rejected: X01Reject) {
            return missing(rejected.reasonCode, evidence, setOf("ABDMNV-VIEW", "X01-COMPILE"))
        }
    }

    private fun rejected(reason: String) = ResearchResult(FormalResult("REJECTED", reason = reason))

    private fun missing(
        reason: String, facts: Map<String, String> = emptyMap(), used: Set<String> = emptySet(),
    ) = ResearchResult(FormalResult("UNKNOWN", reason = reason, mechanisms = used), facts, used, sources)
}

