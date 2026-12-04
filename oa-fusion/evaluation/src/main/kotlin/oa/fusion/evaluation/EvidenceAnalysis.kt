// Codex, 2026-12-04. Independent graph reconstruction, paired tests, and interaction identifiability.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.util.SplittableRandom
import kotlin.io.path.createDirectories

internal data class TraceEvent(val run: String, val seq: Long, val mechanism: String, val version: String,
                               val phase: String, val inputRefs: List<String>, val output: String, val reason: String)
internal data class Link(val run: String, val reference: String, val producer: TraceEvent, val consumer: TraceEvent)

internal fun loadTrace(path: Path): List<TraceEvent> = readTsv(path, traceHeader).map { row ->
    require(row[0].isNotEmpty() && row[2].isNotEmpty()) { "Trace requires a run and mechanism" }
    val seq = row[1].toLongOrNull() ?: throw IllegalArgumentException("Not a trace event sequence")
    TraceEvent(row[0], seq, row[2], row[3], row[4], row[5].split(',').filter { it.isNotEmpty() }, row[6], row[7])
}

private fun traceLinks(events: List<TraceEvent>): Triple<List<Link>, Int, List<String>> {
    val result = mutableListOf<Link>()
    val problems = mutableListOf<String>()
    var unmapped = 0
    for ((run, from) in events.groupBy { it.run }) {
        val producers = mutableMapOf<String, TraceEvent>()
        var lastSequence: Long? = null
        for (event in from) {
            if (lastSequence != null && event.seq <= lastSequence) problems += "$run: NON_MONOTONIC_SEQUENCE: ${event.seq}"
            lastSequence = event.seq
            if (event.phase == "CONSUMED") {
                for (ref in event.inputRefs) {
                    val source = producers[ref]
                    if (source == null) unmapped++ else result += Link(run, ref, source, event)
                }
            }
            if (event.phase == "PRODUCED" && event.output.isNotEmpty()) {
                if (producers.putIfAbsent(event.output, event) != null) problems += "$run: DUPLICATE_OUTPUT: ${event.output}"
            }
        }
    }
    return Triple(result, unmapped, problems)
}

internal fun writeGraph(out: Path, results: Map<String, ArmResult>) {
    val linksByArm = results.values.associateWith { traceLinks(it.events) }
    val metadata = linksByArm.entries.joinToString(",\n") { (run, audit) ->
        """{"arm":${quote(run.arm.id)},"invocations":${run.events.count { it.phase == "INVOKED" }},
             "explicit_consumptions":${run.events.count { it.phase == "CONSUMED" }},
             "produced_objects":${run.events.count { it.phase == "PRODUCED" }},
             "observed_edges":${audit.first.size},"unmapped_consumed_refs":${audit.second},
             "problems":[${audit.third.joinToString(",") { quote(it) }}]}"""
    }
    val edges = linksByArm.entries.asSequence().flatMap { (run, audit) ->
        audit.first.asSequence().map { edge ->
            """{"arm":${quote(run.arm.id)},"run_id":${quote(edge.run)},"reference":${quote(edge.reference)},
                "producer":${quote(edge.producer.mechanism)},"producer_version":${quote(edge.producer.version)},
                "produce_seq":${edge.producer.seq},"consumer":${quote(edge.consumer.mechanism)},
                "consumer_version":${quote(edge.consumer.version)},"consume_seq":${edge.consumer.seq}}"""
        }
    }
    val nodes = results.values.asSequence().flatMap { run ->
        run.events.asSequence().map { node ->
            """{"arm":${quote(run.arm.id)},"run_id":${quote(node.run)},"seq":${node.seq},"mechanism":${quote(node.mechanism)},"version":${quote(node.version)},"phase":${quote(node.phase)},"input":[${node.inputRefs.joinToString(",") { quote(it) }}],"output":${quote(node.output)},"reason":${quote(node.reason)}}"""
        }
    }
    Files.newBufferedWriter(out.resolve("FDA_EXECUTION_GRAPH.json"), UTF_8).use { writer ->
        writer.appendLine("""{"schema":"oa-fusion-evaluation-observation-1","basis":"PRODUCED followed by explicit CONSUMED in same run","trace_is_runtime_self_report":true,"runs":[$metadata],"nodes":[""")
        writer.append(nodes.joinToString(",\n"))
        writer.appendLine("],\"edges\":[")
        writer.append(edges.joinToString(",\n"))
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
            val producedRefs = tagged.filter { it.phase == "PRODUCED" && it.output.isNotEmpty() }.map { it.output }.toSet()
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

private fun observedMechanisms(result: ArmResult): Set<String> = result.events
    .filter { it.phase in setOf("INVOKED", "PRODUCED", "CONSUMED") }.map { it.mechanism }.toSet()

private fun invokedByCase(result: ArmResult, mechanism: String): Set<String> = result.events
    .filter { it.mechanism == mechanism && it.phase in setOf("INVOKED", "PRODUCED", "CONSUMED") }.map { it.run }.toSet()

private fun Observation.numeric() = if (correct) 1 else 0

private fun comparedRows(base: ArmResult, tested: ArmResult): List<Pair<Observation, Observation>> =
    base.observations.values.mapNotNull { ref -> tested.observations[ref.gold.id]?.let { ref to it } }

internal fun pairedAblations(out: Path, results: Map<String, ArmResult>, switches: Set<String>) {
    val full = results.getValue("full")
    val links = traceLinks(full.events).first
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
        val consumptionWitnesses = links.asSequence().filter { it.producer.mechanism in affected }.map { it.run }.distinct().count()
        val contribution = when {
            evidence != "MEASURED" -> "UNIDENTIFIED"
            consumptionWitnesses == 0 -> "NO_PRODUCED_CONSUMED_EDGE"
            gains == 0 && losses == 0 -> "NO_SCORE_CHANGE_ON_PANEL"
            else -> "PAIRED_SCORE_CHANGE_WITH_CONSUMPTION"
        }
        groups += listOf(id, target.joinToString(","), evidence, matched.size, witnesses,
            gains.takeIf { evidence == "MEASURED" }, losses.takeIf { evidence == "MEASURED" },
            changed.takeIf { evidence == "MEASURED" }, ci?.first, ci?.second, "$consumptionWitnesses/$contribution")
        if (evidence == "MEASURED") {
            matched.forEach { (b, t) ->
                flips += listOf(id, b.gold.id, b.gold.group, b.correct, t.correct, b.disposition, t.disposition,
                    b.answer?.time, t.answer?.time)
            }
        }
    }
    writeTsv(out.resolve("G1_ABLATION_MATRIX.tsv"), listOf("arm", "disabled", "identification", "paired_n", "opportunity_witnesses",
        "wrong_to_right", "right_to_wrong", "outcome_changed", "delta_ci_lo", "delta_ci_hi", "consumption_witnesses_and_disposition"), groups.asSequence())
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
    require(panels.all { Files.notExists(output.resolve(it)) }) { "Use a fresh run directory" }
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
        if (panel == "G0") matrix += Arm("trace-off", traced = false)
        if (panel == "G1") {
            matrix += experimentalGroups.filterValues { switches.containsAll(it) }
                .map { (id, targets) -> Arm(id, targets) }
            matrix += switches.sorted().map { Arm("off-$it", listOf(it)) }
        }
        if (panel == "G2") {
            val inherited = captures["G1"]?.firstOrNull { it.arm.id == "full" && it.problems.isEmpty() }
            val mechanismsByCase = inherited?.events?.filter { it.phase in setOf("PRODUCED","CONSUMED") }
                ?.groupBy(TraceEvent::run)?.values?.map { steps -> steps.map(TraceEvent::mechanism).toSet() }
            val feasible = pairs.filter { (a, b) ->
                a in switches && b in switches && (mechanismsByCase == null || mechanismsByCase.any { a in it && b in it })
            }
            matrix += feasible.flatMap { listOf(it.first, it.second) }.distinct().sorted().map { Arm("off-$it", listOf(it)) }
            matrix += feasible.map { (a, b) -> Arm("pair-$a+$b", listOf(a, b)) }
        }
        if (panel in listOf("G1", "G2") && switches.isNotEmpty()) {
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
        if (panel == "G0") writeOpportunities(dir, full, mechanismInventory)
        if (panel == "G1") pairedAblations(dir, results, switches)
        if (panel == "G2") interactions(dir, results)
        if (panel == "D") writeValidationAudit(dir, full)
    }
    Files.writeString(output.resolve("RUN_RECEIPT.json"), """
        {"status":"EVIDENCE_COLLECTED","independence":"PARTIAL_SAME_OS_ACCOUNT","runtime_jar_sha256":${quote(sha256(runtimeJar))},
         "oracle":"separate Kotlin process and generated answers","sham":"no-op separate run",
         "used_panel_titles":[${selected.joinToString(",") { quote(it) }}],"measured_jvm_process_wall":true,
         "jvm_memory_and_cpu":"NOT_MEASURED","panels":[${allChecks.joinToString(",")}]}
    """.trimIndent() + "\n", UTF_8)
}

