// Codex, 2026-12-04. Connect finite typed predicate search, historical evidence filtering and MRX feedback to learning.
package oa.fusion.kernel

import logic.capability.CandidateEvidenceFilter
import logic.capability.CanonicalJson
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.ComposedCandidate
import logic.capability.EvalBudget
import logic.capability.EvidenceStatus
import logic.capability.Expr
import logic.capability.InMemoryResolver
import logic.capability.PublicExample
import logic.capability.countNodes
import logic.capability.sha256
import logic.e3.pack02.MRX2EActionFeedback
import logic.e3.pack02.MRX2EPlanner
import logic.e3.pack02.MRX2EPlannerInput

data class InductionDecision(
    val status: String,
    val reason: String = "",
    val expression: Expr? = null,
    val canonical: String = "",
    val generated: Int = 0,
    val surviving: Int = 0,
    val mechanisms: Set<String> = emptySet(),
    val sourceRefs: List<String> = emptyList(),
    val suggestion: Map<String, String> = emptyMap(),
)

data class PlanningFeedback(
    val action: String,
    val status: String,
    val evidenceVersionBefore: Int,
    val evidenceVersionAfter: Int,
    val candidateCountBefore: Int?,
    val candidateCountAfter: Int?,
)

data class PlanningDecision(
    val action: String,
    val reason: String,
    val mechanisms: Set<String> = emptySet(),
    val sourceRefs: List<String> = emptyList(),
    val evidenceVersion: Int = 0,
)

object HistoricalLearning {
    private const val baseline = "f57bb6962acf372322a605d7e4f525424fedc82d"
    private const val evidenceRef = "$baseline:src/main/kotlin/logic/capability/CandidateEvidenceFilter.kt#CandidateEvidenceFilter.filter"
    private const val mrxRef = "$baseline:src/main/kotlin/logic/e3/pack02/MRX2E.kt#MRX2EPlanner.choose"
    private val fieldName = Regex("[A-Za-z_][A-Za-z0-9_]{0,31}")

    /**
     * The grammar covers atoms, negated atoms, and pairs of atom tests over distinct fields.
     * Treat each full finite-domain truth signature as one alternative before promoting it.
     */
    fun select(
        schema: Map<String, List<String>>,
        observations: List<LearningExample>,
        maxCandidates: Int = 256,
    ): InductionDecision {
        if (maxCandidates !in 1..256 || schema.size !in 1..8 || observations.size !in 1..256) {
            return InductionDecision("REJECTED", "invalid_induction_budget")
        }
        if (schema.any { (field, values) ->
                !fieldName.matches(field) || values.size !in 1..16 || values.distinct() != values ||
                    values.any { it.isBlank() || it.length > 96 }
            } || observations.any { sample ->
                sample.fields.keys != schema.keys || sample.fields.any { (key, value) -> value !in schema.getValue(key) }
            } || observations.map { it.id }.distinct().size != observations.size
        ) {
            return InductionDecision("REJECTED", "invalid_induction_evidence")
        }
        var domainSize = 1
        for (values in schema.values) {
            domainSize *= values.size
            if (domainSize > 256) return InductionDecision("RESOURCE_LIMIT", "finite_domain_budget")
        }
        if (observations.map { it.expected }.toSet().size < 2) {
            return InductionDecision("AMBIGUOUS", "positive_and_negative_evidence_required")
        }

        val order = schema.toSortedMap()
        val inputs = order.mapValues { CapType.Str }
        val candidates = mutableListOf<ComposedCandidate>()
        fun offer(expr: Expr, depth: Int): Boolean {
            if (candidates.size == maxCandidates) return false
            val canonical = CanonicalJson.expr(expr)
            candidates += ComposedCandidate(
                expr, canonical, sha256(canonical), countNodes(expr), depth, emptyList(), "oa_fusion_finite_predicate",
            )
            return true
        }

        // For binary domains the other equality already implements negation, avoiding redundant candidates.
        val byField = order.map { (field, values) ->
            val tests = values.sorted().map { Expr.Eq(Expr.Arg(field, CapType.Str), Expr.Const(CapValue.Str(it))) }
            if (values.size > 2) tests + tests.map { Expr.Not(it) } else tests
        }
        fun limited() = InductionDecision("RESOURCE_LIMIT", "candidate_budget", generated = candidates.size)
        for (atom in byField.flatten()) if (!offer(atom, if (atom is Expr.Not) 3 else 2)) return limited()
        for (leftField in byField.indices) for (rightField in leftField + 1 until byField.size) {
            for (left in byField[leftField]) for (right in byField[rightField]) {
                val depth = if (left is Expr.Not || right is Expr.Not) 4 else 3
                if (!offer(Expr.And(left, right), depth) || !offer(Expr.Or(left, right), depth)) return limited()
            }
        }
        val filter = CandidateEvidenceFilter(InMemoryResolver())
        val checked = filter.filter(
            inputs,
            candidates,
            observations.map { sample ->
                PublicExample(sample.fields.mapValues { CapValue.Str(it.value) }, CapValue.Bool(sample.expected))
            },
            order.mapValues { (_, values) -> values.sorted().map { CapValue.Str(it) } },
            EvalBudget(maxSteps = 16, maxCallDepth = 1),
        )
        val selected = if (checked.status == EvidenceStatus.IDENTIFIED) checked.survivors.single() else null
        val seen = observations.map { it.fields }.toSet()
        val suggestion = checked.distinguishingQueries.asSequence()
            .map { point -> point.mapValues { (_, value) -> (value as CapValue.Str).value } }
            .firstOrNull { it !in seen }.orEmpty()
        return InductionDecision(
            if (selected != null) "IDENTIFIED" else checked.status.name,
            checked.reason ?: if (selected == null) "multiple_finite_behaviors" else "",
            selected?.body,
            selected?.canonical.orEmpty(),
            candidates.size,
            checked.evaluations.count { it.consistent },
            setOf("B0-INTERPRET"),
            listOf(evidenceRef),
            suggestion,
        )
    }

    /**
     * The caller supplies events from its executed request and evidence steps.
     * A miss with no lawful action or unpaid oracle remains a stop.
     */
    fun replan(
        feedback: List<PlanningFeedback>,
        allowedActions: List<String>,
        oracleBudget: Int,
        oracleRequired: Set<String> = emptySet(),
        strategy: String = "DYNAMIC",
    ): PlanningDecision {
        if (strategy !in setOf("DYNAMIC", "FIXED", "STATIC") || oracleBudget !in 0..256 ||
            feedback.size > 256 || allowedActions.size > 32 || feedback.any {
                it.evidenceVersionBefore < 0 || it.evidenceVersionAfter < it.evidenceVersionBefore ||
                    (it.candidateCountBefore ?: 0) < 0 || (it.candidateCountAfter ?: 0) < 0
            } || feedback.zipWithNext().any { (old, new) -> old.evidenceVersionAfter != new.evidenceVersionBefore }
        ) {
            return PlanningDecision("STOP", "INVALID_EXECUTION_FEEDBACK")
        }
        val evidenceVersion = feedback.lastOrNull()?.evidenceVersionAfter ?: 0
        val actions = allowedActions.distinct()
        val decision = MRX2EPlanner().choose(
            MRX2EPlannerInput(
                strategy = strategy,
                actionHistory = feedback.map { event ->
                    MRX2EActionFeedback(
                        event.action, event.status, event.evidenceVersionBefore, event.evidenceVersionAfter,
                        event.candidateCountBefore, event.candidateCountAfter, 0, 0, "OA_FUSION_REQUEST_FEEDBACK",
                    )
                },
                allowedNextActions = actions,
                frozenInitialQueue = actions,
                remainingOracleBudget = oracleBudget,
                oracleRequiredActions = oracleRequired,
                evidenceVersion = evidenceVersion,
                evidenceDigest = sha256(feedback.joinToString("\n")),
                candidateDigest = sha256(feedback.joinToString(",") { it.candidateCountAfter.toString() }),
                trainingConflict = feedback.lastOrNull()?.status == "TRAINING_CONFLICT",
                hasLegalExperiment = actions.isNotEmpty(),
            ),
        )
        return PlanningDecision(decision.action, decision.reason, setOf("MRX-SEARCH"), listOf(mrxRef), decision.evidenceVersionUsed)
    }
}
