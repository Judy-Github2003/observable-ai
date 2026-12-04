// Codex, 2026-12-04. Independent graph reconstruction, paired tests, and interaction identifiability.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.util.SplittableRandom
import kotlin.io.path.createDirectories

internal data class TraceEvent(val run: String, val seq: Long, val mechanism: String, val version: String,
                               val phase: String, val inputRefs: List<String>, val output: String, val reason: String,
                               val operationId: String? = null, val parentId: String? = null,
                               val producerRefs: List<String>? = null, val outputRef: String? = null,
                               val contentSha: String? = null)
internal data class Link(val run: String, val reference: String, val producer: TraceEvent, val consumer: TraceEvent)

internal fun loadTrace(path: Path): List<TraceEvent> = Files.newBufferedReader(path, UTF_8).useLines { lines ->
    val iterator = lines.iterator()
    require(iterator.hasNext()) { "Empty trace file" }
    val header = iterator.next().removePrefix("\uFEFF").split('\t')
    require(header == traceHeader || header == occurrenceTraceHeader) { "Unknown trace schema" }
    val hasOccurrence = header == occurrenceTraceHeader
    iterator.asSequence().map { line ->
        val row = line.split('\t')
        require(row.size == header.size && row[0].isNotEmpty() && row[2].isNotEmpty()) { "Invalid trace row" }
        val seq = row[1].toLongOrNull() ?: throw IllegalArgumentException("Not a trace event sequence")
        fun refs(value: String) = value.split(',').filter { it.isNotEmpty() }
        TraceEvent(row[0], seq, row[2], row[3], row[4], refs(row[5]), row[6], row[7],
            row.getOrNull(8), row.getOrNull(9), if (hasOccurrence) refs(row[10]) else null,
            row.getOrNull(11), row.getOrNull(12))
    }.toList()
}

private val validContentHash = Regex("[a-f0-9]{64}")

private data class TraceAudit(val links: List<Link>, val unresolved: Int, val problems: List<String>)

private fun traceLinks(events: List<TraceEvent>): TraceAudit {
    val result = mutableListOf<Link>()
    val problems = mutableListOf<String>()
    var unmapped = 0
    for ((run, from) in events.groupBy { it.run }) {
        val producers = mutableMapOf<String, TraceEvent>()
        val operationOutputs = mutableMapOf<String, TraceEvent>()
        val operations = mutableSetOf<String>()
        var lastSequence: Long? = null
        for (event in from) {
            if (lastSequence != null && event.seq <= lastSequence) problems += "$run: NON_MONOTONIC_SEQUENCE: ${event.seq}"
            lastSequence = event.seq
            val operation = event.operationId
            if (operation != null) {
                if (operation.isBlank()) problems += "$run: MISSING_OPERATION_ID: ${event.seq}"
                if (event.parentId?.isNotBlank() == true && event.parentId !in operations)
                    problems += "$run: UNKNOWN_PARENT_OPERATION: ${event.parentId}"
                if (event.parentId == operation) problems += "$run: SELF_PARENT_OPERATION: $operation"
                if (operation in operations) problems += "$run: DUPLICATE_OPERATION: $operation"
            }
            if (event.phase == "CONSUMED") {
                if (event.producerRefs != null) {
                    // The extended protocol has both occurrence-level operation IDs and output IDs. Require both to agree.
                    unmapped += event.inputRefs.count { it.startsWith("unresolved/") }
                    for (output in event.inputRefs.filterNot { it.startsWith("unresolved/") }) {
                        val source = producers[output]
                        if (source?.operationId == null || source.operationId !in event.producerRefs) {
                            unmapped++
                            val nonProducer = event.producerRefs.firstNotNullOfOrNull { op ->
                                operationOutputs[op]?.takeIf { it.outputRef == output }
                            }
                            problems += "$run: INVALID_CONSUMED_OCCURRENCE: ${event.mechanism}#$output:${nonProducer?.phase.orEmpty()}"
                        } else result += Link(run,output,source,event)
                    }
                    val expectedOps = event.inputRefs.mapNotNull { producers[it]?.operationId }
                    for (ref in event.producerRefs - expectedOps.toSet()) {
                        if (ref !in operationOutputs) problems += "$run: NONPRIOR_CONSUMED_OPERATION: $ref"
                        else if (operationOutputs.getValue(ref).outputRef !in event.inputRefs)
                            problems += "$run: PRODUCER_OPERATION_OUTPUT_MISMATCH: $ref"
                    }
                } else for (ref in event.inputRefs) {
                    val source = producers[ref]
                    if (source == null) unmapped++ else result += Link(run,ref,source,event)
                }
            }
            val output = event.outputRef ?: event.output
            if (event.phase == "PRODUCED") {
                if (event.outputRef != null && output.isBlank()) problems += "$run: MISSING_OUTPUT_OCCURRENCE: ${event.seq}"
                if (output.isNotEmpty() && producers.putIfAbsent(output,event) != null) problems += "$run: DUPLICATE_OUTPUT: $output"
                if (event.contentSha != null && !event.contentSha.matches(validContentHash))
                    problems += "$run: MISSING_OR_BAD_CONTENT_HASH: ${event.seq}"
            }
            if (operation != null) {
                operations += operation
                if (output.isNotEmpty()) operationOutputs[operation] = event
            }
        }
    }
    return TraceAudit(result,unmapped,problems)
}
internal fun writeGraph(out: Path, results: Map<String, ArmResult>) {
    val linksByArm = results.values.associateWith { traceLinks(it.events) }
    val metadata = linksByArm.entries.joinToString(",\n") { (run, audit) ->
        """{"arm":${quote(run.arm.id)},"invocations":${run.events.count { it.phase == "INVOKED" }},
             "explicit_consumptions":${run.events.count { it.phase == "CONSUMED" }},
             "produced_objects":${run.events.count { it.phase == "PRODUCED" }},
             "observed_edges":${audit.links.size},"unmapped_consumed_refs":${audit.unresolved},
             "occurrence_schema":${run.events.any { it.operationId != null }},
             "configured":${run.events.count { it.phase == "CONFIGURED" }},
             "pruned":${run.events.count { it.phase == "PRUNED" }},
             "selected":${run.events.count { it.phase == "SELECTED" }},
             "problems":[${audit.problems.joinToString(",") { quote(it) }}]}"""
    }
    val edges = linksByArm.entries.asSequence().flatMap { (run, audit) ->
        audit.links.asSequence().map { edge ->
            """{"arm":${quote(run.arm.id)},"run_id":${quote(edge.run)},"reference":${quote(edge.reference)},
                "producer":${quote(edge.producer.mechanism)},"producer_version":${quote(edge.producer.version)},
                "produce_seq":${edge.producer.seq},"consumer":${quote(edge.consumer.mechanism)},
                "consumer_version":${quote(edge.consumer.version)},"consume_seq":${edge.consumer.seq}}"""
        }
    }
    val nodes = results.values.asSequence().flatMap { run ->
        run.events.asSequence().map { node ->
            """{"arm":${quote(run.arm.id)},"run_id":${quote(node.run)},"seq":${node.seq},"mechanism":${quote(node.mechanism)},"version":${quote(node.version)},"phase":${quote(node.phase)},"input":[${node.inputRefs.joinToString(",") { quote(it) }}],"output":${quote(node.output)},"reason":${quote(node.reason)},"operation_id":${quote(node.operationId.orEmpty())},"parent_operation_id":${quote(node.parentId.orEmpty())},"producer_refs":[${node.producerRefs.orEmpty().joinToString(",") { quote(it) }}],"output_ref":${quote(node.outputRef.orEmpty())},"content_sha256":${quote(node.contentSha.orEmpty())}}"""
        }
    }
    Files.newBufferedWriter(out.resolve("FDA_EXECUTION_GRAPH.json"), UTF_8).use { writer ->
        writer.appendLine("""{"schema":"oa-fusion-evaluation-observation-1","basis":"PRODUCED followed by explicit CONSUMED in same run","trace_is_runtime_self_report":true,"runs":[$metadata],"nodes":[""")
        nodes.forEachIndexed { index, node ->
            if (index > 0) writer.appendLine(",")
            writer.append(node)
        }
        writer.appendLine("],\"edges\":[")
        edges.forEachIndexed { index, edge ->
            if (index > 0) writer.appendLine(",")
            writer.append(edge)
        }
        writer.appendLine("]}")
    }
}

internal fun writeOpportunities(out: Path, result: ArmResult, allMechanisms: List<String>) {
    val lookup = result.events.groupBy { it.run }
    val found = result.observations.values.asSequence().flatMap { scored ->
        val operations = lookup[scored.gold.id].orEmpty()
        val opportunities = when (scored.gold.domain) {
            "SEMANTIC" -> language + if (scored.gold.expected == "EXACT") formal else emptyList()
            else -> formal
        }
        allMechanisms.asSequence().map { id ->
            val tagged = operations.filter { it.mechanism == id }
            val opportunity = id in opportunities
            val produced = tagged.count { it.phase == "PRODUCED" }
            val consumedInputs = tagged.sumOf { if (it.phase == "CONSUMED") it.inputRefs.size else 0 }
            val producedRefs = tagged.filter { it.phase == "PRODUCED" }.map { it.outputRef ?: it.output }.filter { it.isNotEmpty() }.toSet()
            val consumedOutputs = operations.filter { it.phase == "CONSUMED" }.sumOf { event -> event.inputRefs.count { it in producedRefs } }
            val state = when {
                tagged.isNotEmpty() -> "TRACE_OBSERVED"
                !result.measurable -> "OBSERVATION_INCOMPLETE"
                opportunity -> "NO_TRACE_WITNESS"
                else -> "NO_PREREGISTERED_OPPORTUNITY"
            }
            listOf(scored.gold.id, scored.gold.domain, scored.gold.group, id, opportunity, state,
                tagged.count { it.phase == "INVOKED" }, produced, consumedInputs, consumedOutputs)
        }
    }
    writeTsv(out.resolve("G0_OPPORTUNITIES.tsv"), listOf("id", "domain", "group", "mechanism", "expected_opportunity",
        "observation", "invoked_count", "produced_count", "input_refs_consumed", "output_refs_consumed"), found)
}

private fun writeSemanticStages(out: Path, result: ArmResult) {
    val eventsByCase = result.events.groupBy(TraceEvent::run)
    val stages = mapOf(
        "boundaries" to setOf("STCN-SEG","TEACHER-SEG"),
        "lexical_pos_morphology" to setOf("SSE-LEX","SSE-POS","SSE-MORPH"),
        "structure" to setOf("GSC-CHART","GSC-VALID"),
        "roles_and_scope" to setOf("SSE-VAL","SCVC-SEM","SL2-EVENT"),
        "typed_projection" to setOf("L2G-BRIDGE"),
        "answer_computation" to setOf("ES-FORMAL","SL2-STATE","RELATION-VIEW"),
    )
    val rows = result.observations.values.filter { it.gold.domain=="SEMANTIC" }.asSequence().flatMap { scored ->
        val trace = eventsByCase[scored.gold.id].orEmpty()
        stages.asSequence().map { (stage,mechanisms) ->
            val steps = trace.filter { it.mechanism in mechanisms }
            listOf(scored.gold.id,scored.gold.group,scored.gold.cluster,stage,
                steps.count { it.phase=="INVOKED" },steps.count { it.phase=="PRODUCED" },steps.count { it.phase=="CONSUMED" },
                steps.count { it.phase in setOf("REJECTED","NO_RESULT","PRUNED") },scored.answer?.status,
                scored.disposition,if (stage=="answer_computation") scored.correct else null)
        }
    }
    writeTsv(out.resolve("SEMANTIC_STAGE_OBSERVATIONS.tsv"),listOf("id","group","cluster","stage","invoked",
        "produced","consumed","reject_no_result_pruned","final_status","final_disposition","independently_scored_answer_only"),rows)
}
private fun observedMechanisms(result: ArmResult): Set<String> = result.events
    .filter { it.phase in setOf("INVOKED", "PRODUCED", "CONSUMED") }.map { it.mechanism }.toSet()

private fun invokedByCase(result: ArmResult, mechanism: String): Set<String> = result.events
    .filter { it.mechanism == mechanism && it.phase in setOf("INVOKED", "PRODUCED", "CONSUMED") }.map { it.run }.toSet()

private fun Observation.numeric() = if (correct) 1 else 0

private fun comparedRows(base: ArmResult, tested: ArmResult): List<Pair<Observation, Observation>> =
    base.observations.values.mapNotNull { ref -> tested.observations[ref.gold.id]?.let { ref to it } }

internal fun pairedAblations(out: Path, results: Map<String, ArmResult>, switches: Set<String>) {
    val full = results.getValue("full")
    val links = traceLinks(full.events).links
    val groups = mutableListOf<List<Any?>>()
    val flips = mutableListOf<List<Any?>>()
    for ((id, target) in experimentalGroups + switches.associate { "off-$it" to listOf(it) } + results.values.filter { it.arm.id == "random-single" }.associate { it.arm.id to it.arm.disabled }) {
        val tested = results[id]
        if (tested == null) {
            groups += listOf(id, target.joinToString(","), "NOT_RUN", null, null, null, null, null, null, null, null)
            continue
        }
        val matched = comparedRows(full, tested)
        val oldMechanisms = observedMechanisms(full)
        val newMechanisms = observedMechanisms(tested)
        val affected = target.filter { it in oldMechanisms }
        val escaped = affected.filter { it in newMechanisms }
        val evidence = when {
            !full.measurable || !tested.measurable -> "OBSERVATION_INCOMPLETE"
            affected.isEmpty() -> "NO_OBSERVED_OPPORTUNITY"
            escaped.isNotEmpty() -> "DISABLE_NOT_VERIFIED"
            else -> "MEASURED"
        }
        val gains = matched.count { !it.first.correct && it.second.correct }
        val losses = matched.count { it.first.correct && !it.second.correct }
        val changed = matched.count { it.first.answer?.copy(time = null) != it.second.answer?.copy(time = null) }
        val ci = if (evidence == "MEASURED") numMeasure(matched, { it.first.gold.cluster }, {
            (it.second.numeric() - it.first.numeric()).toDouble()
        }) else null
        val witnesses = affected.flatMap { invokedByCase(full, it) }.toSet().size
        val consumptionWitnesses = links.asSequence().filter { it.producer.mechanism in affected }.map { it.run }.toSet()
        val causalWitnesses = matched.filter { (before,after) -> before.correct != after.correct && before.gold.id in consumptionWitnesses }.size
        val contribution = when {
            evidence != "MEASURED" -> "UNIDENTIFIED"
            consumptionWitnesses.isEmpty() -> "NO_PRODUCED_CONSUMED_EDGE"
            gains == 0 && losses == 0 -> "NO_SCORE_CHANGE_ON_PANEL"
            causalWitnesses > 0 -> "PAIRED_SCORE_CHANGE_WITH_SAME_CASE_CONSUMPTION"
            else -> "SCORE_CHANGE_WITHOUT_SAME_CASE_CONSUMPTION"
        }
        groups += listOf(id, target.joinToString(","), evidence, matched.size, witnesses,
            gains.takeIf { evidence == "MEASURED" }, losses.takeIf { evidence == "MEASURED" },
            changed.takeIf { evidence == "MEASURED" }, ci?.first, ci?.second, "${consumptionWitnesses.size}/$causalWitnesses/$contribution")
        if (evidence == "MEASURED") {
            matched.forEach { (b, t) ->
                flips += listOf(id, b.gold.id, b.gold.group, b.correct, t.correct, b.disposition, t.disposition,
                    b.answer?.time, t.answer?.time)
            }
        }
    }
    writeTsv(out.resolve("G1_ABLATION_MATRIX.tsv"), listOf("arm", "disabled", "identification", "paired_n", "opportunity_witnesses",
        "wrong_to_right", "right_to_wrong", "outcome_changed", "delta_ci_lo", "delta_ci_hi", "consumption_cases_score_flip_cases_and_disposition"), groups.asSequence())
    writeTsv(out.resolve("G1_PAIRED_OUTCOMES.tsv"), listOf("arm", "id", "group", "full_correct", "intervention_correct",
        "full_disposition", "intervention_disposition", "full_ns", "intervention_ns"), flips.asSequence())
}

private data class Factor(val full: Observation, val a: Observation, val b: Observation, val off: Observation) {
    val interaction get() = full.numeric() - a.numeric() - b.numeric() + off.numeric()
}

internal fun interactions(out: Path, results: Map<String, ArmResult>) {
    val full = results.getValue("full")
    val matrix = mutableListOf<List<Any?>>()
    val details = mutableListOf<List<Any?>>()
    for ((a, b) in pairs) {
        val ref = "$a+$b"
        // +A leaves A enabled, removing only B. Reversed selection would invert path evidence.
        val onlyA = results["off-$b"]
        val onlyB = results["off-$a"]
        val neither = results["pair-$ref"]
        val allCasesOfA = invokedByCase(full, a)
        val allCasesOfB = invokedByCase(full, b)
        val aloneA = onlyA?.let { invokedByCase(it, a) }.orEmpty()
        val aloneB = onlyB?.let { invokedByCase(it, b) }.orEmpty()
        val pairedMechanismOpportunity = allCasesOfA.intersect(allCasesOfB)
        val eligible = pairedMechanismOpportunity.intersect(aloneA).intersect(aloneB)
        val status = when {
            onlyA == null || onlyB == null || neither == null -> "NOT_RUN"
            listOf(full, onlyA, onlyB, neither).any { !it.measurable } -> "OBSERVATION_INCOMPLETE"
            pairedMechanismOpportunity.isEmpty() -> "NO_JOINT_OPPORTUNITY"
            invokedByCase(onlyA, b).isNotEmpty() || invokedByCase(onlyB, a).isNotEmpty() ||
                invokedByCase(neither, a).isNotEmpty() || invokedByCase(neither, b).isNotEmpty() -> "DISABLE_NOT_VERIFIED"
            eligible.isEmpty() -> "UNIDENTIFIED_DEPENDENCY"
            else -> "MEASURED"
        }
        val value = if (status == "MEASURED" && onlyA != null && onlyB != null && neither != null) {
            eligible.sorted().map { id ->
                Factor(full.observations.getValue(id), onlyA.observations.getValue(id),
                    onlyB.observations.getValue(id), neither.observations.getValue(id))
            }
        } else emptyList()
        val ci = numMeasure(value, { it.full.gold.cluster }, { it.interaction.toDouble() })
        value.forEach { f ->
            details += listOf(ref, f.full.gold.id, f.full.gold.group, f.off.correct, f.a.correct, f.b.correct,
                f.full.correct, f.interaction, f.off.answer?.time, f.a.answer?.time, f.b.answer?.time, f.full.answer?.time)
        }
        matrix += listOf(ref, status, pairedMechanismOpportunity.size, eligible.size,
            value.takeIf { it.isNotEmpty() }?.map { it.interaction }?.average(), ci?.first, ci?.second,
            value.count { it.interaction > 0 }.takeIf { value.isNotEmpty() },
            value.count { it.interaction < 0 }.takeIf { value.isNotEmpty() })
    }
    writeTsv(out.resolve("G2_INTERACTION_MATRIX.tsv"), listOf("pair", "identification", "joint_trace_opportunity",
        "both_independent_single_arm_witnesses", "interaction", "ci_lo", "ci_hi", "positive_cases", "negative_cases"), matrix.asSequence())
    writeTsv(out.resolve("G2_PAIRED_OUTCOMES.tsv"), listOf("pair", "id", "group", "zero", "A", "B", "AB",
        "interaction", "zero_ns", "A_ns", "B_ns", "AB_ns"), details.asSequence())
}

internal fun launchMatrix(
    java: Path, runtimeJar: Path, frozen: Path, output: Path, selected: List<String>,
    switches: Set<String>, timeout: Long, runtimeArgs: List<String>, mechanismInventory: List<String>,
) {
    validateFreeze(frozen, selected)
    require(Files.notExists(output.resolve("RUN_RECEIPT.json"))) { "Output already contains a completed run" }
    require(Files.isRegularFile(java) && Files.isRegularFile(runtimeJar)) { "Use absolute paths to a JVM and a runtime JAR" }
    require(supportedPanels.all { Files.notExists(output.resolve(it)) }) { "Use a fresh run directory" }
    val runner = EvaluationRun(java, runtimeJar, frozen, output, timeout, runtimeArgs)
    require(switches.all { it.matches(Regex("[A-Z0-9:_-]{1,64}")) }) { "Invalid intervention selector" }
    val artifactHash = sha256(runtimeJar)
    output.createDirectories()
    val captures = linkedMapOf<String, List<Capture>>()
    val allChecks = mutableListOf<String>()
    for (panel in selected) {
        val dir = output.resolve(panel)
        Files.createDirectory(dir)
        val matrix = mutableListOf(Arm("full"), Arm("restored"), Arm("sham"))
        if (panel in setOf("G0","N0")) matrix += Arm("trace-off", traced = false)
        if (panel in setOf("G1","N1","H")) {
            matrix += experimentalGroups.filterValues { switches.containsAll(it) }
                .map { (id, targets) -> Arm(id, targets) }
            matrix += switches.sorted().map { Arm("off-$it", listOf(it)) }
        }
        if (panel in setOf("G2","N2")) {
            val inherited = captures[if (panel == "N2") "N1" else "G1"]?.firstOrNull { it.arm.id == "full" && it.problems.isEmpty() }
            val mechanismsByCase = inherited?.events?.filter { it.phase in setOf("PRODUCED","CONSUMED") }
                ?.groupBy(TraceEvent::run)?.values?.map { steps -> steps.map(TraceEvent::mechanism).toSet() }
            val feasible = pairs.filter { (a, b) ->
                a in switches && b in switches && (mechanismsByCase == null || mechanismsByCase.any { a in it && b in it })
            }
            matrix += feasible.flatMap { listOf(it.first, it.second) }.distinct().sorted().map { Arm("off-$it", listOf(it)) }
            matrix += feasible.map { (a, b) -> Arm("pair-$a+$b", listOf(a, b)) }
        }
        if (panel in listOf("G1", "G2","N1","N2") && switches.isNotEmpty()) {
            val pool = switches.sorted()
            val random = SplittableRandom(42120 + panel.last().code.toLong())
            matrix += Arm("random-single", listOf(pool[random.nextInt(pool.size)]))
        }
        // Restore comes after changes. Sham is a real no-op execution in a fresh process with identical input.
        val order = matrix.filterNot { it.id == "restored" } + matrix.single { it.id == "restored" }
        captures[panel] = order.map { runner.capture(panel, it) }
    }
    require(sha256(runtimeJar) == artifactHash) { "Candidate JAR changed during the run" }
    for ((panel, jobs) in captures) {
        // All student JVMs across all panels exited before reading the contents of the gold files.
        val dir = output.resolve(panel)
        val results = jobs.associate { it.arm.id to runner.grade(panel, it) }
        val full = results.getValue("full")
        val restored = equivalent(full, results.getValue("restored"))
        val sham = equivalent(full, results.getValue("sham"))
        val traceOff = results["trace-off"]?.let { equivalent(full, it) }
        allChecks += """{"panel":${quote(panel)},"arms":${results.size},"measured":${results.values.count { it.measurable }},
                     "restored_equals_full":$restored,"sham_equals_full":$sham,"trace_off_equals_full":$traceOff}"""
        summarizeMetrics(dir.resolve("METRICS.tsv"), results)
        writeGraph(dir, results)
        if (panel in setOf("G0","N0","H")) writeOpportunities(dir, full, mechanismInventory)
        if (panel in novelPanels || panel == "H") writeSemanticStages(dir, full)
        if (panel in setOf("G1","N1","H")) pairedAblations(dir, results, switches)
        if (panel in setOf("G2","N2")) interactions(dir, results)
        if (panel in setOf("D","ND")) writeValidationAudit(dir, full)
    }
    Files.writeString(output.resolve("RUN_RECEIPT.json"), """
        {"status":"EVIDENCE_COLLECTED","independence":"PARTIAL_SAME_OS_ACCOUNT","runtime_jar_sha256":${quote(sha256(runtimeJar))},
         "oracle":"separate Kotlin process and generated answers","sham":"no-op separate run",
         "used_panel_titles":[${selected.joinToString(",") { quote(it) }}],"measured_jvm_process_wall":true,
         "jvm_resources":"optional child CPU/peak-heap receipt; hardware RSS not measured","panels":[${allChecks.joinToString(",")}]}
    """.trimIndent() + "\n", UTF_8)
}

