// Codex, 2026-12-04. Bound authorized evidence, feedback plans and version transitions for normal-request learning.
package oa.fusion.runtime

import oa.fusion.kernel.HistoricalLearning
import oa.fusion.kernel.HistoricalEbp
import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.LearningExample
import oa.fusion.kernel.LearningReceipt
import oa.fusion.kernel.PlanningFeedback
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path

internal enum class LearningPhase { EMPTY, ACTIVE, REVOKED, RESTORED, FEEDBACK, SHAM }
internal enum class LearningAlgorithm { V2, HISTORICAL }

internal class LearningBatch(private val learner: LearnedKernel, input: Path, val phase: LearningPhase,
                             private val algorithm: LearningAlgorithm, private val disabled: Set<String>) {
    private data class EvidenceRow(val purpose: String, val verify: Boolean, val example: LearningExample)

    private val evidence = Files.newBufferedReader(input, UTF_8).use { reader ->
        require(reader.readLine()?.removePrefix("\uFEFF") == "id\tpurpose\tpartition\tfields\texpected") { "training header" }
        reader.lineSequence().filter { it.isNotBlank() }.take(513).map { row ->
            val parts = row.split('\t', limit = 6)
            require(parts.size == 5 && identifier.matches(parts[0]) && identifier.matches(parts[1]) &&
                parts[2] in setOf("TRAIN", "VERIFY") && parts[4] in setOf("true", "false")) { "invalid learning record" }
            val fields = requireNotNull(bindFields(parts[3])) { "invalid training fields" }
            EvidenceRow(parts[1], parts[2] == "VERIFY", LearningExample(parts[0], fields, parts[4] == "true"))
        }.toList().also { require(it.size <= 512) { "learning record budget" } }.groupBy { it.purpose }
    }
    private val attempted = mutableSetOf<String>()

    fun initialize(observer: (TraceEvent) -> Unit) {
        if (phase in setOf(LearningPhase.EMPTY, LearningPhase.FEEDBACK, LearningPhase.SHAM)) return
        for (purpose in evidence.keys.sorted()) update(purpose, ExecutionTrace("learning-init-$purpose", observer), emptyList())
    }

    fun afterMiss(request: RunRequest, result: RunResult, runId: String, observer: (TraceEvent) -> Unit): Boolean {
        if (phase != LearningPhase.FEEDBACK || result.reason != "NO_MATCHING_CAPABILITY") return false
        val prefix = predicatePrefix(request) ?: return false
        val text = request.text.trim()
        if (!text.startsWith(prefix, ignoreCase = true)) return false
        val purpose = parseGoal(text.substring(prefix.length))?.purpose ?: return false
        if (purpose in attempted || purpose !in evidence) return false
        val trace = ExecutionTrace("$runId~feedback", observer)
        val miss = artifactId("absent-capability", runId, purpose, result.reason)
        trace.emit("LEARNING-FEEDBACK", "PRODUCED", output = miss, reason = "OBSERVED_ORDINARY_REQUEST_MISS")
        if ("KVA-EBP" !in disabled) {
            val route = trace.within("KVA-EBP", listOf(miss), "BOUNDED_FDA1_FEEDBACK_ROUTE") {
                val hasReference = evidence.getValue(purpose).any { !it.verify }
                val routed = HistoricalEbp.route("FEEDBACK", true, false, true, hasReference, refs = listOf(miss))
                trace.emit("KVA-EBP", "CONSUMED", listOf(miss), reason = routed.destination)
                routed
            }
            if (route.destination != "TEACH_CANDIDATE_OR_CONTRACT") return false
        }
        val next = if ("MRX-SEARCH" in disabled) "STOP" else {
            val planned = trace.within("MRX-SEARCH", listOf(miss)) {
                HistoricalLearning.replan(listOf(PlanningFeedback("LOCATE_CAPABILITY", "NO_CANDIDATE", 0, 0, 0, 0)),
                    listOf("USE_OBSERVATION"), 1, setOf("USE_OBSERVATION"))
            }
            System.err.println("OA_LEARNING\t$purpose\tfeedback\t${planned.action}\t${planned.reason}\t" +
                planned.sourceRefs.joinToString(","))
            planned.action
        }
        if (next != "USE_OBSERVATION") return false
        val planned = artifactId("feedback-plan", miss, next)
        trace.emit("MRX-SEARCH", "CONSUMED", listOf(miss), reason = next)
        trace.emit("MRX-SEARCH", "PRODUCED", listOf(miss), planned, next)
        return update(purpose, trace, listOf(planned))
    }

    private fun update(purpose: String, trace: ExecutionTrace, inputs: List<String>): Boolean {
        if (!attempted.add(purpose)) return false
        if ("V2-RULE" in disabled && algorithm == LearningAlgorithm.V2 ||
            "FINITE-PREDICATE" in disabled && algorithm == LearningAlgorithm.HISTORICAL || "B0-REG" in disabled) return false
        val rows = evidence.getValue(purpose)
        val train = rows.filterNot { it.verify }.map { it.example }
        val verify = rows.filter { it.verify }.map { it.example }
        if (train.isEmpty() || verify.isEmpty()) return false
        val schema = train.flatMap { it.fields.entries }.groupBy({ it.key }, { it.value }).mapValues { it.value.distinct() }
        val identity = "rule-" + artifactId("acquisition", purpose, algorithm.name,
            train.map { Triple(it.id, it.fields.toSortedMap(), it.expected) }.toString()).substringAfter(':').take(24)
        val mechanism = if (algorithm == LearningAlgorithm.HISTORICAL) "FINITE-PREDICATE" else "V2-RULE"
        val observed = artifactId("training-batch", purpose, train.toString())
        trace.emit("AUTHORIZED-OBSERVATIONS", "PRODUCED", inputs, observed, "cases=${train.size}")
        val proposal = trace.within(mechanism, listOf(observed)) {
            learner.propose(identity, 1, schema, train, purpose = purpose,
                activeQuery = "MRX-SEARCH" !in disabled, historical = algorithm == LearningAlgorithm.HISTORICAL)
        }
        receipt(purpose, "propose", proposal)
        val candidate = artifactId("candidate", identity, proposal.status, proposal.contentHash)
        trace.emit(mechanism, "CONSUMED", listOf(observed), candidate, "generated=${proposal.generated}|surviving=${proposal.surviving}")
        if (proposal.status != "PROPOSED") return false
        val active = trace.within("B0-REG", listOf(candidate), "VERIFY_AND_ACTIVATE") {
            learner.verifyAndActivate(identity, 1, verify)
        }
        receipt(purpose, "activate", active)
        val activation = artifactId("activation", identity, active.status, active.activationId)
        trace.emit("B0-REG", if (active.status == "ACTIVE") "PRODUCED" else "REJECTED", listOf(candidate), activation,
            "verified=${active.verified}/${active.verificationCount}")
        if (active.status != "ACTIVE") return false
        if (phase == LearningPhase.REVOKED || phase == LearningPhase.RESTORED) {
            val revoked = learner.revoke(identity, 1, "bounded_study_revocation", proposal.evidenceHash)
            receipt(purpose, "revoke", revoked)
            require(revoked.status == "REVOKED") { "study withdrawal did not revoke its capability" }
            if (phase == LearningPhase.RESTORED) {
                val restored = learner.restore(identity, 1, 2, verify)
                receipt(purpose, "restore", restored)
                require(restored.status == "ACTIVE" && restored.contentHash == active.contentHash) { "study restore changed the pin" }
            }
        }
        return true
    }

    private fun receipt(purpose: String, stage: String, receipt: LearningReceipt) {
        System.err.println(listOf("OA_LEARNING", purpose, stage, receipt.status, receipt.id, receipt.version.toString(),
            receipt.contentHash, receipt.reason, "budget=256", "generated=${receipt.generated}", "surviving=${receipt.surviving}",
            "verified=${receipt.verified}/${receipt.verificationCount}", receipt.source, receipt.evidenceHash)
            .joinToString("\t", transform = ::escaped))
    }
}
