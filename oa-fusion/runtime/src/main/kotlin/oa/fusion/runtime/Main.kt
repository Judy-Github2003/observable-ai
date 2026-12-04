// Codex, 2026-12-04. CLI boundary and separate research batch inputs/outputs.
// Codex, 2026-12-04. Expose bounded candidate administration and ordinary research request options.
package oa.fusion.runtime

import oa.fusion.kernel.X01Research
import oa.fusion.kernel.LearnedKernel
import oa.fusion.language.LanguageMode
import java.io.BufferedWriter
import java.lang.management.ManagementFactory
import java.lang.management.MemoryType
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption.CREATE_NEW
import java.nio.file.StandardOpenOption.WRITE
import java.nio.file.StandardCopyOption
import kotlin.io.path.Path
import kotlin.system.exitProcess

fun main(args: Array<String>) {
    exitProcess(RuntimeCommand().execute(args))
}

class RuntimeCommand {
    fun execute(args: Array<String>): Int = try {
        when (args.firstOrNull()) {
            "batch" -> batch(options(args.drop(1)))
            "run" -> single(args.drop(1))
            "meta-capability" -> capabilityCommand(args.drop(1))
            "meta-policy" -> policyCommand(args.drop(1))
            "meta-diagnose" -> diagnoseMeta(args.drop(1))
            "research" -> {
                require(args.size >= 2) { "research requires a mechanism and its declared arguments" }
                val result = UnifiedRuntime().research(args[1], args.drop(2))
                println(listOf(result.result.status, result.result.value, result.result.reason,
                    result.consumed.sorted().joinToString(","), result.evidence.toSortedMap().entries.joinToString("|")).joinToString("\t", transform = ::escaped))
                0
            }
            "x01-demo" -> {
                require(args.size in 2..3) { "x01-demo NEW_DIRECTORY [DISABLED_MECHANISMS]" }
                val directory = Path(args[1]).toAbsolutePath().normalize()
                require(!Files.exists(directory)) { "x01-demo requires a new evidence directory" }
                Files.createDirectories(directory)
                val disabled = args.getOrNull(2).orEmpty().split(',').filter(String::isNotBlank).toSet()
                val result = X01Research.demonstrate(directory.resolve("x01-state.sqlite"), disabled)
                val report = listOf(result.result.status, result.result.value, result.result.reason,
                    result.consumed.sorted().joinToString(","), result.evidence.toSortedMap().entries.joinToString("|")).joinToString("\t", transform = ::escaped)
                Files.writeString(directory.resolve("X01_RECEIPT.tsv"), "status\tvalue\treason\tconsumed\tevidence\n" + report + "\n", UTF_8)
                println(report)
                0
            }
            "recall-demo" -> {
                require(args.size == 2) { "recall-demo requires a new output directory" }
                runRecallDemo(Path(args[1]).toAbsolutePath().normalize())
            }
            "learning-demo" -> {
                require(args.size == 2) { "learning-demo requires a new output directory" }
                learningDemo(Path(args[1]).toAbsolutePath().normalize())
            }
            "version" -> { println("oa-fusion-01r JVM " + Runtime.version()); 0 }
            else -> {
                println("Usage: run [--state FILE] DOMAIN INPUT | batch --input FILE --output FILE [--trace FILE] [--disable IDS] [--lexical FILE] [--knowledge FILE] [--memory FILE] [--semantic-mode MODE] [--state FILE] [--training TSV] [--phase PHASE] [--learning-algorithm ALGORITHM] | recall-demo NEW_DIRECTORY | learning-demo NEW_DIRECTORY | x01-demo NEW_DIRECTORY | research MECHANISM ARGS | meta-capability ACTION ... | meta-policy ACTION ... | meta-diagnose INPUT OUTPUT [TRACE] | version")
                if (args.isEmpty() || args[0] == "--help") 0 else 2
            }
        }
    } catch (error: Exception) {
        System.err.println("OA-FUSION-01R: " + (error.message ?: error.javaClass.simpleName))
        2
    }

    private fun single(args: List<String>): Int {
        val options = linkedMapOf<String, String>()
        val allowed = setOf("--state", "--trace", "--id") + policyOptions
        var index = 0
        while (index < args.size && args[index].startsWith("--")) {
            val key = args[index]
            require(key in allowed && key !in options && index + 1 < args.size) { "unknown or repeated run option " + key }
            options[key] = args[index + 1]
            index += 2
        }
        val input = args.drop(index)
        require(input.size >= 2) { "run requires DOMAIN and input" }
        val domain = Domain.valueOf(input.first().uppercase())
        val id = options["--id"] ?: "cli"
        require(researchRequestId.matches(id)) { "invalid ordinary request id" }
        val state = options["--state"]?.let { Path(it).toAbsolutePath().normalize() }
        val policyPath = options["--policy-state"]?.let { Path(it).toAbsolutePath().normalize() }
        val trace = options["--trace"]?.let { Path(it).toAbsolutePath().normalize() }
        val policyInputs = options["--policy-training-ids"]?.let { Path(it).toRealPath() }
        val outputs = listOfNotNull(state, policyPath, trace)
        require(outputs.indices.all { i -> outputs.take(i).none { aliases(it, outputs[i]) } } &&
            (policyInputs == null || outputs.none { aliases(it, policyInputs) })) { "run path aliases an independent input or output" }
        fun run(observer: (TraceEvent) -> Unit): RunResult = state?.let(::LearnedKernel).use { registry ->
            UnifiedRuntime(learner = registry, x09 = policySession(options)).run(id,
                RunRequest.of(domain, input.drop(1).joinToString(" ")), observer = observer)
        }
        val result = if (trace == null) run({}) else Files.newBufferedWriter(trace, UTF_8, CREATE_NEW, WRITE).use { writer ->
            writer.appendLine(traceHeader)
            run { writer.appendLine(it.wire()) }
        }
        println(listOf(result.status, result.value, result.reason).joinToString("\t", transform = ::escaped))
        return 0
    }

    private fun batch(opts: Map<String, String>): Int {
        val input = Path(opts.getValue("--input")).toRealPath()
        val output = Path(opts.getValue("--output")).toAbsolutePath().normalize()
        val trace = opts["--trace"]?.let { Path(it).toAbsolutePath().normalize() }
        val lexical = opts["--lexical"]?.let { Path(it).toRealPath() }
        val knowledge = opts["--knowledge"]?.let { Path(it).toRealPath() }
        val memory = opts["--memory"]?.let { Path(it).toRealPath() }
        val training = opts["--training"]?.let { Path(it).toRealPath() }
        val storedState = opts["--state"]?.let { Path(it).toAbsolutePath().normalize() }
        val policyPath = opts["--policy-state"]?.let { Path(it).toAbsolutePath().normalize() }
        val policyInput = opts["--policy-training-ids"]?.let { Path(it).toRealPath() }
        val destinations = listOfNotNull(output, trace, storedState, policyPath)
        val sources = listOfNotNull(input, lexical, knowledge, memory, training, policyInput)
        require(destinations.indices.all { i -> destinations.take(i).none { aliases(it, destinations[i]) } }) {
            "independent policy, capability and report paths must differ"
        }
        require(trace == null || !aliases(output, trace)) { "output and trace paths must differ" }
        require(storedState == null || listOfNotNull(output, trace).none { aliases(storedState, it) }) { "state cannot alias a report" }
        require(destinations.none { path -> sources.any { aliases(path, it) } }) { "a report aliases an input or frozen asset" }
        require(training != null || opts.keys.none { it in setOf("--phase", "--learning-algorithm") }) { "study options require training input" }

        val disabled = opts["--disable"].orEmpty().split(',').filter(String::isNotBlank).toSet()
        require(disabled.intersect(setOf("B0-IR", "B0-INTERPRET", "INPUT", "DELIVERY")).isEmpty()) {
            "core safety and infrastructure mechanisms cannot be disabled"
        }
        val phase = opts["--phase"]?.let(LearningPhase::valueOf) ?: LearningPhase.ACTIVE
        val algorithm = opts["--learning-algorithm"]?.let(LearningAlgorithm::valueOf) ?: LearningAlgorithm.V2
        val mode = opts["--semantic-mode"]?.let(LanguageMode::valueOf) ?: LanguageMode.CONTEXTUAL
        val outputTemp = tempSibling(output)
        val traceTemp = trace?.let(::tempSibling)
        val study = if (storedState == null && training != null) Files.createTempDirectory("oa-fusion-01r-learning-") else null
        val state = storedState ?: study?.resolve("capability.sqlite")
        try {
            val cpuBefore = processCpu()
            state?.let(::LearnedKernel).use { registry -> FrozenKnowledge(lexical, knowledge).use { data ->
                val recall = memory?.let(::V1Recall)
                val runtime = UnifiedRuntime(data, registry, recall?.let { old -> { text -> old.find(text)?.provenanceSha256 } }, mode, policySession(opts))
                val learning = training?.let { LearningBatch(requireNotNull(registry), it, phase, algorithm, disabled) }
                if (traceTemp == null) writeBatch(runtime, disabled, input, outputTemp, null, learning)
                else Files.newBufferedWriter(traceTemp, UTF_8).use { writeBatch(runtime, disabled, input, outputTemp, it, learning) }
                if (trace != null && traceTemp != null) publish(traceTemp, trace)
                publish(outputTemp, output)
                val c = data.counters()
                System.err.println("OA_KNOWLEDGE lexical_queries=" + c.lexicalQueries + " lexical_misses=" + c.lexicalMisses +
                    " semantic_queries=" + c.semanticQueries + " semantic_misses=" + c.semanticMisses)
                val cpu = processCpu()?.let { end -> cpuBefore?.let { start -> (end - start).coerceAtLeast(0) } }
                val heap = ManagementFactory.getMemoryPoolMXBeans().filter { it.type == MemoryType.HEAP }.sumOf { it.peakUsage?.used ?: 0 }
                System.err.println("OA_RESOURCES cpu_nanos=$cpu peak_heap_bytes=$heap chart_attempts=${runtime.chartAttempts()}")
            } }
        } finally {
            Files.deleteIfExists(outputTemp)
            if (traceTemp != null) Files.deleteIfExists(traceTemp)
            if (study != null) {
                for (name in listOf("capability.sqlite", "capability.sqlite-shm", "capability.sqlite-wal", "capability.sqlite-journal"))
                    Files.deleteIfExists(study.resolve(name))
                Files.deleteIfExists(study)
            }
        }
        return 0
    }

    private fun writeBatch(runtime: UnifiedRuntime, disabled: Set<String>, input: Path, output: Path, trace: BufferedWriter?,
                           learning: LearningBatch?) {
        trace?.appendLine(traceHeader)
        val observe: (TraceEvent) -> Unit = { trace?.appendLine(it.wire()) }
        learning?.initialize(observe)
        Files.newBufferedReader(input, UTF_8).use { reader ->
            require(reader.readLine()?.removePrefix("\uFEFF") == "id\tdomain\targs") { "unexpected input header" }
            Files.newBufferedWriter(output, UTF_8).use { writer ->
                writer.appendLine("id\tdomain\tstatus\tvalue\treason\telapsed_ns")
                val seen = mutableSetOf<String>()
                reader.lineSequence().forEach { row ->
                    val cells = row.split('\t', limit = 3)
                    require(cells.size == 3 && cells[0].matches(Regex("[A-Za-z0-9_.-]{1,100}")) && seen.add(cells[0])) {
                        "malformed or duplicate input id"
                    }
                    require(seen.size <= 3000) { "too many batch records" }
                    val domain = Domain.valueOf(cells[1])
                    val start = System.nanoTime()
                    val request = RunRequest.of(domain, cells[2])
                    val initial = runtime.run(cells[0], request, disabled, observe)
                    val result = if (learning?.afterMiss(request, initial, cells[0], observe) == true)
                        runtime.run(cells[0] + "~after-update", request, disabled, observe) else initial
                    writer.appendLine(listOf(cells[0], domain.name, result.status, result.value, result.reason,
                        (System.nanoTime() - start).toString()).joinToString("\t", transform = ::escaped))
                }
            }
        }
    }

    private fun options(words: List<String>): Map<String, String> {
        require(words.size % 2 == 0) { "each batch option requires a value" }
        val allowed = setOf("--input", "--output", "--trace", "--disable", "--lexical", "--knowledge", "--memory",
            "--semantic-mode", "--state", "--training", "--phase", "--learning-algorithm") + policyOptions
        return buildMap {
            words.chunked(2).forEach { (key, value) ->
                require(key in allowed && key !in this) { "unknown or repeated option $key" }
                put(key, value)
            }
        }
    }

    private fun aliases(first: Path, second: Path): Boolean =
        first == second || (Files.exists(first) && Files.exists(second) && Files.isSameFile(first, second))

    private fun tempSibling(path: Path): Path {
        Files.createDirectories(path.parent)
        return Files.createTempFile(path.parent, ".oa-fusion-", ".tmp")
    }

    private fun publish(temp: Path, dest: Path) {
        Files.move(temp, dest, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
    }
}

private fun processCpu(): Long? = (ManagementFactory.getOperatingSystemMXBean() as? com.sun.management.OperatingSystemMXBean)
    ?.processCpuTime?.takeIf { it >= 0 }

internal fun escaped(value: String): String = value.replace("\\", "\\\\")
    .replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
