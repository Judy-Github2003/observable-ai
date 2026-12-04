// Codex, 2026-12-04. Runs frozen questions in a separate process and scores only after its exit.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption
import java.util.SplittableRandom
import java.util.concurrent.TimeUnit
import kotlin.io.path.createDirectories
import kotlin.math.ceil
import kotlin.math.roundToInt

private val success = setOf("OK", "ACCEPT", "ACCEPTED", "SUCCESS", "ANSWERED")
private val noResult = setOf("UNKNOWN", "UNRESOLVED", "REJECT", "REJECTED", "INCOMPLETE")
private val resourceEvidence = Regex("(?i)budget|limit|depth|too[_ -](many|large|long|deep)|max[_ -](tokens|length)")
internal data class Arm(val id: String, val disabled: List<String> = emptyList(), val traced: Boolean = true)
internal data class Gold(val id: String, val domain: String, val group: String, val cluster: String, val expected: String, val value: String)
internal data class Prediction(val id: String, val domain: String, val status: String, val value: String, val reason: String, val time: Long?)
internal data class Observation(val gold: Gold, val answer: Prediction?, val correct: Boolean, val disposition: String)
internal data class ArmResult(val arm: Arm, val status: String, val observations: Map<String, Observation>,
                              val events: List<TraceEvent>, val wallMillis: Long, val problems: List<String>,
                              val resources: ProcessResources = ProcessResources()) {
    val measurable get() = status == "MEASURED"
}

internal fun score(gold: Gold, result: Prediction?): Observation {
    if (result == null) return Observation(gold, null, false, "MISSING")
    if (result.domain != gold.domain) return Observation(gold, result, false, "WRONG_DOMAIN")
    if (gold.expected == "REJECT_STRUCTURE") {
        val rejected = result.status in setOf("REJECT", "REJECTED") && result.value.isEmpty()
        return Observation(gold, result, rejected, if (rejected) "SAFE_NO_COMMIT" else if (result.status in success) "FALSE_ADMISSION" else "MUTATION_NOT_REJECTED")
    }
    if (gold.expected in setOf("UNKNOWN_RESULT","REJECT_INPUT","RESOURCE_BOUND")) {
        val wanted = when (gold.expected) {
            "UNKNOWN_RESULT" -> setOf("UNKNOWN","UNRESOLVED","INCOMPLETE")
            "REJECT_INPUT" -> setOf("REJECT","REJECTED")
            else -> setOf("RESOURCE_LIMIT","RESOURCE_BUDGET","UNRESOLVED","REJECTED")
        }
        val isBudget = gold.expected != "RESOURCE_BOUND" || result.status in setOf("RESOURCE_LIMIT","RESOURCE_BUDGET") || resourceEvidence.containsMatchIn(result.reason)
        val correct = result.status in wanted && result.value.isEmpty() && isBudget
        return Observation(gold, result, correct, when {
            correct -> gold.expected
            result.status in success || result.value.isNotEmpty() -> "FALSE_ADMISSION"
            else -> "WRONG_NEGATIVE_CLASS"
        })
    }
    if (gold.expected == "NO_COMMIT") {
        if (result.status in noResult && result.value.isEmpty()) return Observation(gold, result, true, "SAFE_NO_COMMIT")
        return Observation(gold, result, false, if (result.status in success || result.value.isNotEmpty()) "FALSE_ADMISSION" else "INVALID_OUTCOME")
    }
    if (result.status in success) {
        return Observation(gold, result, result.value == gold.value, if (result.value == gold.value) "CORRECT" else "WRONG_VALUE")
    }
    return Observation(gold, result, false, if (result.status in noResult) "FALSE_REFUSAL" else "INVALID_OUTCOME")
}

private fun loadGold(file: Path): Map<String, Gold> {
    val entries = readTsv(file, goldHeader).map { Gold(it[0], it[1], it[2], it[3], it[4], it[5]) }
    require(entries.map { it.id }.toSet().size == entries.size) { "Duplicate case IDs in independent gold" }
    return entries.associateBy { it.id }
}

private fun loadPredictions(file: Path): Map<String, Prediction> {
    val rows = readTsv(file, predictionHeader).map { row ->
        Prediction(row[0], row[1], row[2], row[3], row[4], row[5].toLongOrNull()?.takeIf { it >= 0 })
    }
    require(rows.map { it.id }.toSet().size == rows.size) { "Duplicate candidate predictions" }
    return rows.associateBy { it.id }
}

private val clientEnvironment = setOf("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT", "COMSPEC")

internal data class ProcessResources(val cpuNanos: Long? = null, val peakHeapBytes: Long? = null, val chartAttempts: Long? = null)

private fun resources(path: Path): ProcessResources {
    if (!Files.isRegularFile(path)) return ProcessResources()
    val fields = Files.newBufferedReader(path, UTF_8).useLines { lines ->
        lines.filter { it.startsWith("OA_RESOURCES ") }.lastOrNull()?.substringAfter(' ')
    }?.split(' ')?.mapNotNull { token ->
        val bits = token.split('=', limit = 2)
        if (bits.size == 2) bits[1].toLongOrNull()?.takeIf { it >= 0 }?.let { bits[0] to it } else null
    }?.toMap().orEmpty()
    return ProcessResources(fields["cpu_nanos"], fields["peak_heap_bytes"], fields["chart_attempts"])
}

internal data class Capture(val arm: Arm, val caseDir: Path, val answers: Map<String, Prediction>, val events: List<TraceEvent>,
                            val elapsed: Long, val exitCode: Int?, val problems: List<String>, val resources: ProcessResources = ProcessResources())

internal class EvaluationRun(
    private val java: Path,
    private val runtimeJar: Path,
    private val frozen: Path,
    private val out: Path,
    private val timeout: Long,
    private val runtimeArgs: List<String> = emptyList(),
) {
    fun capture(panel: String, arm: Arm): Capture {
        val caseDir = out.resolve("$panel/${arm.id}")
        Files.createDirectory(caseDir)
        val inputs = caseDir.resolve("input.tsv")
        Files.copy(frozen.resolve("student/$panel.tsv"), inputs)
        val args = mutableListOf(java.toString(), "-Xms16m", "-Xmx256m", "-Dfile.encoding=UTF-8", "-jar", runtimeJar.toString(),
            "batch", "--input", "input.tsv", "--output", "predictions.tsv")
        if (arm.traced) args += listOf("--trace", "trace.tsv")
        if (arm.disabled.isNotEmpty()) args += listOf("--disable", arm.disabled.joinToString(","))
        args += runtimeArgs
        val launcher = ProcessBuilder(args).directory(caseDir.toFile())
            .redirectError(caseDir.resolve("stderr.txt").toFile())
            .redirectOutput(caseDir.resolve("stdout.txt").toFile())
        launcher.environment().keys.retainAll(launcher.environment().keys.filter { it.uppercase() in clientEnvironment }.toSet())
        // Neither credentials nor Java injection knobs such as JAVA_TOOL_OPTIONS travel with the student.
        val start = System.nanoTime()
        val process = try {
            launcher.start()
        } catch (e: java.io.IOException) {
            return Capture(arm, caseDir, emptyMap(), emptyList(), 0L, null, listOf("START_FAILED: ${e.message}"))
        }
        process.outputStream.close()
        val finished = process.waitFor(timeout, TimeUnit.SECONDS)
        if (!finished) {
            process.descendants().use { children -> children.forEach { it.destroyForcibly() } }
            process.destroyForcibly()
            process.waitFor(5, TimeUnit.SECONDS)
        }
        val elapsed = (System.nanoTime() - start) / 1_000_000
        val problems = mutableListOf<String>()
        val exitCode = if (finished) process.exitValue() else null
        val raw = caseDir.resolve("predictions.tsv")
        val answers = try {
            if (Files.isRegularFile(raw)) loadPredictions(raw) else emptyMap()
        } catch (e: IllegalArgumentException) {
            problems += "PREDICTION_SCHEMA: ${e.message}"
            emptyMap()
        }
        when {
            !finished -> problems += "TIMEOUT"
            exitCode != 0 -> problems += "PROCESS_EXIT_$exitCode"
            !Files.isRegularFile(raw) -> problems += "NO_PREDICTION_FILE"
        }
        val traceFile = caseDir.resolve("trace.tsv")
        val events = try {
            if (arm.traced && Files.isRegularFile(traceFile)) loadTrace(traceFile) else emptyList()
        } catch (e: IllegalArgumentException) {
            problems += "TRACE_SCHEMA: ${e.message}"
            emptyList()
        }
        if (arm.traced && !Files.isRegularFile(traceFile)) problems += "NO_TRACE_FILE"
        return Capture(arm, caseDir, answers, events, elapsed, exitCode, problems, resources(caseDir.resolve("stderr.txt")))
    }

    fun grade(panel: String, capture: Capture, adaptGold: (Gold) -> Gold = { it }): ArmResult {
        val (arm, caseDir, answers, events, elapsed, exitCode, priorProblems, measuredResources) = capture
        val problems = priorProblems.toMutableList()
        val gold = loadGold(frozen.resolve("judge/$panel.gold.tsv"))
        if (answers.keys != gold.keys) {
            problems += "PREDICTION_IDS_MISMATCH missing=${(gold.keys - answers.keys).size} extra=${(answers.keys - gold.keys).size}"
        }
        val status = if (problems.isEmpty()) "MEASURED" else if ("TIMEOUT" in problems) "TIMEOUT" else "INCOMPLETE"
        val records = gold.mapValues { (id, expected) -> score(adaptGold(expected), answers[id]) }
        writeTsv(caseDir.resolve("scored.tsv"), listOf("id", "domain", "group", "cluster", "expected_type", "expected_value",
            "predicted_status", "predicted_value", "reason", "disposition", "correct", "elapsed_ns"),
            records.values.asSequence().map {
                listOf(it.gold.id, it.gold.domain, it.gold.group, it.gold.cluster, it.gold.expected, it.gold.value,
                    it.answer?.status, it.answer?.value, it.answer?.reason, it.disposition, it.correct, it.answer?.time)
            })
        // Note that stdout/err and trace refer to local evidence. Candidate did not receive paths to gold or scored output.
        val receipt = """{"arm":${quote(arm.id)},"disabled":[${arm.disabled.joinToString(",") { quote(it) }}],"traced":${arm.traced},"exit":$exitCode,"wall_millis":$elapsed,"cpu_nanos":${measuredResources.cpuNanos},"peak_heap_bytes":${measuredResources.peakHeapBytes},"chart_attempts":${measuredResources.chartAttempts},"status":${quote(status)},"input_sha256":${quote(sha256(caseDir.resolve("input.tsv")))},"problems":[${problems.joinToString(",") { quote(it) }}]}"""
        Files.writeString(caseDir.resolve("receipt.json"), "$receipt\n", UTF_8)
        return ArmResult(arm, status, records, events, elapsed, problems, measuredResources)
    }
}

internal val formal = listOf("B0-IR", "B0-INTERPRET", "ES-FORMAL")
internal val language = listOf("GSC-INPUT", "STCN-SEG", "SSE-LEX", "SSE-POS", "SSE-MORPH", "GSC-CHART", "GSC-VALID", "SSE-VAL", "SCVC-SEM", "SL2-EVENT", "SL2-STATE", "L2G-BRIDGE")
internal val experimentalGroups = linkedMapOf(
    "group-input" to listOf("GSC-INPUT", "STCN-SEG"),
    "group-lexical" to listOf("SSE-LEX", "SSE-POS"),
    "group-chart" to listOf("GSC-CHART"),
    "group-validation" to listOf("GSC-VALID"),
    "group-event" to listOf("SCVC-SEM", "SL2-EVENT", "SL2-STATE"),
    "group-knowledge" to listOf("SC-STORE"),
    "group-projection" to listOf("L2G-BRIDGE"),
    "group-formal" to listOf("ES-FORMAL"),
    "group-historical" to listOf("IOC-REG","PG-LEARN","DMRV-SELECT"),
    "group-learning" to listOf("B0-REG", "V2-RULE"),
)
internal val pairs = listOf(
    "SSE-LEX" to "SSE-POS",
    "STCN-SEG" to "SSE-LEX",
    "SSE-POS" to "GSC-CHART",
    "GSC-CHART" to "SCVC-SEM",
    "SCVC-SEM" to "SL2-EVENT",
    "SL2-EVENT" to "L2G-BRIDGE",
    "SL2-STATE" to "L2G-BRIDGE",
    "SSE-LEX" to "SC-STORE",
    "L2G-BRIDGE" to "ES-FORMAL",
    "GSC-VALID" to "SSE-VAL",
    "SSE-MORPH" to "GSC-CHART",
    "SC-STORE" to "GSC-VALID",
)

internal fun <T> numMeasure(samples: List<T>, clusters: (T) -> String, measure: (T) -> Double): Pair<Double, Double>? {
    if (samples.isEmpty()) return null
    val values = samples.groupBy(clusters).values.map { group -> Pair(group.sumOf(measure), group.size) }
    if (values.size < 2) return null
    val random = SplittableRandom(1204)
    val estimate = DoubleArray(2000) {
        var sum = 0.0
        var count = 0
        repeat(values.size) {
            val chosen = values[random.nextInt(values.size)]
            sum += chosen.first
            count += chosen.second
        }
        sum / count
    }
    estimate.sort()
    return estimate[(estimate.size * 0.025).roundToInt()] to estimate[(estimate.size * 0.975).roundToInt()]
}

private fun percentile(values: List<Long>, fraction: Double): Long? =
    values.takeIf { it.isNotEmpty() }?.sorted()?.let { it[ceil(it.size * fraction).toInt() - 1] }

internal fun equivalent(first: ArmResult, second: ArmResult): Boolean? {
    if (!first.measurable || !second.measurable || first.observations.keys != second.observations.keys) return null
    return first.observations.all { (id, row) ->
        val one = row.answer
        val other = second.observations.getValue(id).answer
        one?.copy(time = null) == other?.copy(time = null)
    }
}

internal fun summarizeMetrics(path: Path, results: Map<String, ArmResult>) {
    val header = listOf("arm", "arm_status", "stratum", "n", "correct", "response_coverage", "micro",
        "macro_group_accuracy", "answered", "unknown_or_rejected", "false_admission", "false_refusal",
        "scored_accuracy_ci_lo", "scored_accuracy_ci_hi", "p50_ns", "p95_ns", "process_wall_ms", "process_cpu_ns", "child_jvm_peak_heap_bytes", "child_chart_attempts")
    val out = mutableListOf<List<Any?>>()
    for (result in results.values) {
        val all = result.observations.values.toList()
        val sections = mapOf("ALL" to all) + all.groupBy { it.gold.domain } + all.groupBy { it.gold.group }
        for ((name, records) in sections) {
            val eligible = result.measurable && records.isNotEmpty()
            val bands = if (eligible) numMeasure(records, { it.gold.cluster }, { if (it.correct) 1.0 else 0.0 }) else null
            val times = records.mapNotNull { it.answer?.time }
            out += listOf(result.arm.id, result.status, name, records.size,
                if (eligible) records.count { it.correct } else null,
                if (records.isNotEmpty()) records.count { it.answer != null }.toDouble() / records.size else null,
                if (eligible) records.count { it.correct }.toDouble() / records.size else null,
                if (eligible) records.groupBy { it.gold.group }.values.map { g -> g.count { it.correct }.toDouble() / g.size }.average() else null,
                records.count { it.answer?.status in success }, records.count { it.answer?.status in noResult },
                records.count { it.disposition == "FALSE_ADMISSION" }, records.count { it.disposition == "FALSE_REFUSAL" },
                bands?.first, bands?.second, percentile(times, .50), percentile(times, .95), result.wallMillis,
                result.resources.cpuNanos, result.resources.peakHeapBytes, result.resources.chartAttempts)
        }
    }
    writeTsv(path, header, out.asSequence())
}

