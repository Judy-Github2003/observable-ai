// Codex X11, 2026-12-04. Bind study diagnostics to an ordinary failure receipt and a bounded planning budget.
package oa.fusion.runtime

import oa.fusion.kernel.HistoricalEbp
import oa.fusion.kernel.HistoricalLearning
import oa.fusion.kernel.PlanningFeedback
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption.CREATE_NEW

private val diagnosticHeader = listOf(
    "case_id", "arm", "evidence_sha256", "status", "stage", "correct_path", "complete", "local_reference", "candidates",
)
private val diagnosticReceiptHeader = listOf(
    "case_id", "arm", "evidence_sha256", "status", "effective_stage", "route", "plan", "plan_reason", "logical_cost",
    "search_budget", "training_samples", "revisions", "learning_state_changes", "independent_cause", "elapsed_ns",
)
private val diagnosticId = Regex("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
private val evidenceDigest = Regex("[a-f0-9]{64}")
private const val diagnosticCaseBudget = 96
private const val diagnosticActionBudget = 1
private const val diagnosticProtocol = "oa-meta-x11-v1"

private enum class DiagnosticArm { TRUE, MASKED, SHAM }
private enum class DiagnosticStatus { UNKNOWN, UNRESOLVED, REJECTED, RESOURCE_LIMIT, ERROR }
private enum class DiagnosticStage { UNKNOWN, RETRIEVAL, BINDING, CONTRACT, SEARCH, FEEDBACK, EXECUTION }

private enum class ObservationFlag(val value: Boolean?) {
    YES(true), NO(false), UNKNOWN(null),
}

/** The digest identifies an upstream receipt. Its truth is checked by the independent assessor, not inferred from this wire. */
private data class DiagnosticObservation(
    val caseId: String,
    val arm: DiagnosticArm,
    val digest: String,
    val status: DiagnosticStatus,
    val stage: DiagnosticStage,
    val correctPath: ObservationFlag,
    val complete: ObservationFlag,
    val localReference: ObservationFlag,
    val candidates: Int?,
) {
    fun visibleToPlanner(): DiagnosticObservation = when (arm) {
        DiagnosticArm.TRUE -> this
        DiagnosticArm.MASKED -> copy(stage = DiagnosticStage.UNKNOWN, correctPath = ObservationFlag.UNKNOWN,
            complete = ObservationFlag.UNKNOWN, localReference = ObservationFlag.UNKNOWN, candidates = null)
        // Sham provides a receipt-format cue with no information about the faulty boundary or a correct lesson.
        DiagnosticArm.SHAM -> copy(stage = DiagnosticStage.UNKNOWN, correctPath = ObservationFlag.UNKNOWN,
            complete = ObservationFlag.YES, localReference = ObservationFlag.UNKNOWN, candidates = null)
    }
}

private fun diagnosticObservation(row: String): DiagnosticObservation {
    val fields = row.split('\t')
    require(fields.size == diagnosticHeader.size && diagnosticId.matches(fields[0]) && evidenceDigest.matches(fields[2])) {
        "invalid diagnostic observation identity or digest"
    }
    val count = if (fields[8] == "UNKNOWN") null else {
        fields[8].toIntOrNull()?.takeIf { it in 0..4096 }
            ?: throw IllegalArgumentException("diagnostic candidate count outside bounds")
    }
    return DiagnosticObservation(fields[0], DiagnosticArm.valueOf(fields[1]), fields[2], DiagnosticStatus.valueOf(fields[3]),
        DiagnosticStage.valueOf(fields[4]), ObservationFlag.valueOf(fields[5]), ObservationFlag.valueOf(fields[6]),
        ObservationFlag.valueOf(fields[7]), count)
}

private fun diagnoseObservation(input: DiagnosticObservation, observe: (TraceEvent) -> Unit): List<String> {
    val start = System.nanoTime()
    val visible = input.visibleToPlanner()
    val trace = ExecutionTrace("x11-" + input.caseId + "-" + input.arm.name, observe)
    val receipt = artifactId("failure-receipt", input.caseId, input.digest)
    val localization = artifactId("x11-observation", input.digest, visible.stage.name, visible.status.name,
        visible.correctPath.name, visible.complete.name, visible.localReference.name, visible.candidates?.toString() ?: "UNKNOWN")
    val observedStage = visible.stage != DiagnosticStage.UNKNOWN

    trace.emit("X11-RECEIPT", "PRODUCED", output = receipt, reason = "UPSTREAM_FAILURE_DIGEST", version = diagnosticProtocol)
    trace.within("FDA-X11", listOf(receipt), "BOUNDED_OBSERVATION_INTAKE") {
        trace.emit("FDA-X11", "CONSUMED", listOf(receipt), reason = "RECEIPT_DIGEST_REFERENCE", version = diagnosticProtocol)
        trace.emit("FDA-X11", "PRODUCED", listOf(receipt), localization,
            "stage=" + visible.stage.name + "|observed=" + observedStage, version = diagnosticProtocol)
    }
    val route = trace.within("KVA-EBP", listOf(localization), "REUSE_FDA_EBP_CONSUMER") {
        HistoricalEbp.route(visible.stage.name, observedStage, visible.correctPath.value, visible.complete.value,
            visible.localReference.value, refs = listOf(localization))
    }
    val routeRef = artifactId("x11-route", localization, route.destination)
    trace.emit("KVA-EBP", "CONSUMED", listOf(localization), reason = route.destination, version = diagnosticProtocol)
    trace.emit("KVA-EBP", "PRODUCED", listOf(localization), routeRef, route.destination, version = diagnosticProtocol)

    // The historical planner receives a legal queue, never an evaluation answer or an executable correction.
    val allowed = when (route.destination) {
        "TEACH_CANDIDATE_OR_CONTRACT" -> listOf("USE_OBSERVATION", "VERIFY_CONTRACT")
        "DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE" -> listOf("OBSERVE_STAGE", "VERIFY_CONTRACT")
        "OBSERVE_STAGE" -> listOf("OBSERVE_STAGE")
        else -> listOf("VERIFY_CONTRACT", "OBSERVE_STAGE")
    }
    val state = when {
        visible.status == DiagnosticStatus.ERROR -> "ERROR"
        visible.status == DiagnosticStatus.RESOURCE_LIMIT -> "BUDGET_EXHAUSTED"
        visible.correctPath == ObservationFlag.NO && visible.candidates == 0 -> "NO_CANDIDATE"
        !observedStage -> "UNKNOWN"
        else -> "OBSERVED_FAILURE"
    }
    val plan = trace.within("MRX-SEARCH", listOf(routeRef), "PLAN_ONLY_EQUAL_BUDGET") {
        HistoricalLearning.replan(listOf(PlanningFeedback("OBSERVED_MISS", state, 0, 0, visible.candidates, visible.candidates)),
            allowed, diagnosticActionBudget, setOf("USE_OBSERVATION"))
    }
    trace.emit("MRX-SEARCH", "CONSUMED", listOf(routeRef), reason = plan.action, version = diagnosticProtocol)
    trace.emit("MRX-SEARCH", "PRODUCED", listOf(routeRef), artifactId("x11-plan", routeRef, plan.action, plan.reason),
        "PLAN_ONLY|" + plan.reason, version = diagnosticProtocol)

    return listOf(input.caseId, input.arm.name, input.digest, "PLAN_ONLY", visible.stage.name, route.destination,
        plan.action, plan.reason, "1", diagnosticActionBudget.toString(), "0", "0", "0", "PENDING_ASSESSOR",
        (System.nanoTime() - start).toString())
}

/** Separate study boundary. A diagnostic proposal never executes a revision or writes a capability state file. */
internal fun diagnoseMeta(args: List<String>): Int {
    require(args.size in 2..3) { "meta-diagnose INPUT.tsv NEW_OUTPUT.tsv [NEW_TRACE.tsv]" }
    val source = Path.of(args[0]).toRealPath()
    require(Files.isRegularFile(source) && Files.size(source) <= 131_072) { "diagnostic input exceeds bounded TSV size" }
    val output = Path.of(args[1]).toAbsolutePath().normalize()
    val traceFile = args.getOrNull(2)?.let { Path.of(it).toAbsolutePath().normalize() }
    require(output != traceFile && listOfNotNull(output, traceFile).none { Files.exists(it) }) { "diagnostic outputs must be new and distinct" }
    val observations = Files.newBufferedReader(source, UTF_8).use { reader ->
        require(reader.readLine()?.removePrefix("\uFEFF")?.split('\t') == diagnosticHeader) { "diagnostic TSV header" }
        reader.lineSequence().take(diagnosticCaseBudget + 1).map(::diagnosticObservation).toList()
    }
    require(observations.size in 1..diagnosticCaseBudget &&
        observations.distinctBy { it.caseId to it.arm }.size == observations.size) { "diagnostic TSV row budget or duplicate case arm" }
    // Pairs share an upstream observation; otherwise an arm label could change the test fixture silently.
    require(observations.groupBy(DiagnosticObservation::caseId).values.all { paired ->
        val first = paired.first()
        paired.all { it.copy(arm = first.arm) == first }
    }) { "diagnostic arms must share the exact observed receipt" }

    val events = mutableListOf<TraceEvent>()
    val receipts = observations.map { diagnoseObservation(it, events::add) }
    Files.newBufferedWriter(output, UTF_8, CREATE_NEW).use { out ->
        out.appendLine(diagnosticReceiptHeader.joinToString("\t"))
        receipts.forEach { out.appendLine(it.joinToString("\t", transform = ::escaped)) }
    }
    traceFile?.let { path ->
        Files.newBufferedWriter(path, UTF_8, CREATE_NEW).use { out ->
            out.appendLine(traceHeader)
            events.forEach { out.appendLine(it.wire()) }
        }
    }
    return 0
}
