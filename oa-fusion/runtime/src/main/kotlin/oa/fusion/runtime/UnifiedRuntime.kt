// Codex, 2026-12-04. Integrate language projection, actual shared formal calculation and FDA edges.
// Codex, 2026-12-04. Route candidate-only typed composition and action policy through normal tracing.
package oa.fusion.runtime

import oa.fusion.kernel.FormalKernel
import oa.fusion.kernel.FormalResult
import oa.fusion.kernel.HistoricalResearchKernel
import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.X09StrategySession
import oa.fusion.language.LanguageRuntime
import oa.fusion.language.LanguageMode
import oa.fusion.language.LanguageStatus
import oa.fusion.language.LexicalPort
import oa.fusion.language.Scope
import oa.fusion.language.StructureKind
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.HexFormat
import java.util.concurrent.atomic.AtomicLong

enum class Domain { MATH, LOGIC, CODE, SEMANTIC, VALIDATE }

sealed interface RunRequest {
    val text: String
    data class Math(override val text: String) : RunRequest
    data class Logic(override val text: String) : RunRequest
    data class Code(override val text: String) : RunRequest
    data class Semantic(override val text: String, val mode: LanguageMode? = null,
                        val teacherWords: List<String>? = null) : RunRequest
    data class Validate(override val text: String) : RunRequest

    companion object {
        fun of(domain: Domain, text: String): RunRequest = when (domain) {
            Domain.MATH -> Math(text)
            Domain.LOGIC -> Logic(text)
            Domain.CODE -> Code(text)
            Domain.SEMANTIC -> {
                val mode = LanguageMode.entries.firstOrNull { text.startsWith(it.name + "::") }
                val body = if (mode == null) text else text.removePrefix(mode.name + "::")
                if (body.startsWith("TEACHER::")) {
                    val words = body.removePrefix("TEACHER::").split('|')
                    Semantic(words.joinToString(""), mode, words)
                } else Semantic(body, mode)
            }
            Domain.VALIDATE -> Validate(text)
        }
    }
}

data class RunResult(val status: String, val value: String = "", val reason: String = "", val evidence: List<String> = emptyList())

internal fun artifactId(kind: String, vararg data: String): String {
    val digest = MessageDigest.getInstance("SHA-256")
    for (part in listOf(kind) + data) {
        val value = part.toByteArray(StandardCharsets.UTF_8)
        digest.update(value.size.toString().toByteArray(StandardCharsets.US_ASCII))
        digest.update(':'.code.toByte())
        digest.update(value)
    }
    return kind + ":" + HexFormat.of().formatHex(digest.digest())
}

class UnifiedRuntime(private val knowledge: FrozenKnowledge? = null, private val learner: LearnedKernel? = null,
                     private val exactRecall: ((String) -> String?)? = null,
                     private val semanticMode: LanguageMode = LanguageMode.CONTEXTUAL,
                     private val x09: X09StrategySession? = null) {
    private val chartCalls = AtomicLong()
    private val chartCallsOnThread = ThreadLocal.withInitial { 0L }

    fun chartAttempts(): Long = chartCalls.get()
    fun research(mechanism: String, args: List<String>, disabled: Set<String> = emptySet()) =
        HistoricalResearchKernel.run(mechanism, args, disabled)

    fun callLearned(runId: String, domain: Domain, id: String, version: Int, hash: String,
                    fields: Map<String, String>, observer: (TraceEvent) -> Unit = {}): RunResult {
        require(domain in setOf(Domain.MATH, Domain.LOGIC, Domain.CODE)) { "DOMAIN_DOES_NOT_CONSUME_RULE" }
        val provider = learner ?: return RunResult("UNRESOLVED", reason = "LEARNING_STORE_UNAVAILABLE")
        val ref = artifactId("capability", id, version.toString(), hash)
        observer(TraceEvent(runId, 1, "CAPABILITY-SNAPSHOT", version.toString(), "PRODUCED", emptyList(), ref, "PINNED_REQUEST_REFERENCE"))
        val answer = provider.call(id, version, fields, hash)
        if (answer.status != "OK") {
            observer(TraceEvent(runId, 2, "B0-REG", version.toString(), "REJECTED", listOf(ref), "", answer.reason))
            return RunResult(answer.status, answer.value, answer.reason)
        }
        val resultId = artifactId("rule-result", answer.capabilityHash, answer.value)
        observer(TraceEvent(runId, 2, "B0-INTERPRET", version.toString(), "PRODUCED", listOf(ref), resultId, answer.capabilityHash))
        val value = if (domain == Domain.MATH) { if (answer.value == "true") "1" else "0" } else answer.value
        observer(TraceEvent(runId, 3, domain.name + "-RULE-VIEW", version.toString(), "CONSUMED", listOf(resultId),
            artifactId("view",domain.name, value), "SHARED_RULE_VERSION"))
        return RunResult("OK", value)
    }

    private val language = LanguageRuntime(knowledge?.lexicalPort ?: LexicalPort.EMPTY)

    fun run(runId: String, request: RunRequest, disabled: Set<String> = emptySet(), observer: (TraceEvent) -> Unit = {}): RunResult {
        if (request.text.length > 2048) return RunResult("RESOURCE_LIMIT", reason = "INPUT_LENGTH")
        val input = artifactId("request", request.javaClass.simpleName, request.text)
        val enabledLanguage = disabled + if (knowledge?.hasLexical == true) emptySet() else setOf("SSE-LEX")
        val trace = ExecutionTrace(runId, observer)
        var lastResult = ""
        fun emit(mechanism: String, event: String, inputs: List<String>, output: String = "", reason: String = "") =
            trace.emit(mechanism, event, inputs, output, reason)
        emit("INPUT", "PRODUCED", emptyList(), input)
        fun invokeFormal(mechanism: String, inputs: List<String>, action: ((String) -> Unit) -> FormalResult): RunResult {
            if (mechanism in disabled || "ES-FORMAL" in disabled) {
                emit(mechanism, "NO_RESULT", inputs, reason = "MECHANISM_DISABLED")
                return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
            }
            return trace.within(mechanism, inputs) {
                emit(mechanism, "CONSUMED", inputs)
                val answer = action { actual -> emit(actual, "CONSUMED", inputs, reason = "KERNEL_OPERATION") }
                lastResult = artifactId("formal", answer.status, answer.value, answer.reason)
                // The error or unknown verdict is a real output. Delivery keeps its producer edge.
                emit(mechanism, if (answer.status == "OK") "PRODUCED" else "NO_RESULT", inputs, lastResult, answer.reason)
                RunResult(answer.status, answer.value, answer.reason)
            }
        }

        val prefix = predicatePrefix(request)
        val source = request.text.trim()
        val result = trace.within("REQUEST", listOf(input)) {
          if (source.startsWith("compose ", ignoreCase = true) && prefix != null) {
            return@within resolveComposition(source, learner, disabled, input, trace)
          }
          historicalGoal(request, disabled, input, trace, x09, runId) ?: if (prefix != null && source.startsWith(prefix, ignoreCase = true)) {
            val goal = parseGoal(source.substring(prefix.length))
            if (goal == null) RunResult("REJECTED", reason = "PREDICATE_GOAL_SYNTAX")
            else resolveGoal(goal, request is RunRequest.Math, learner, disabled, input, trace)
          } else when (request) {
            is RunRequest.Math -> {
                val parts = mathGrammar.matchEntire(request.text.trim())?.groupValues
                if (parts == null) RunResult("REJECTED", reason = "MATH_SYNTAX")
                else invokeFormal("ES-FORMAL", listOf(input)) { FormalKernel.math(parts[2], parts[1], parts[3], onOperation = it) }
            }
            is RunRequest.Logic -> invokeFormal("FORMAL-LOGIC", listOf(input)) { FormalKernel.logic(request.text, it) }
            is RunRequest.Code -> invokeFormal("FORMAL-CODE", listOf(input)) { FormalKernel.code(request.text, it) }
            is RunRequest.Validate -> {
                val before = chartCallsOnThread.get()
                val verdict = trace.within("GSC-VALID", listOf(input), "EXTERNAL_REFERENCE") { try {
                    val reference = externalReference(request.text)
                    val proof = language.validate(reference.text, reference.candidate)
                    if (proof.accepted) RunResult("OK", "valid") else RunResult("REJECTED", reason = proof.reason)
                } catch (invalid: IllegalArgumentException) {
                    RunResult("REJECTED", reason = invalid.message ?: "REFERENCE_FORMAT")
                } }
                val attempts = chartCallsOnThread.get() - before
                lastResult = artifactId("validation", verdict.status, verdict.reason)
                emit("GSC-VALID", if (verdict.status == "OK") "PRODUCED" else "REJECTED", listOf(input), lastResult,
                    "search_attempts=$attempts|" + verdict.reason)
                verdict
            }
            is RunRequest.Semantic -> {
                val mode = request.mode ?: semanticMode
                val projected = trace.within("LANGUAGE-ANALYZE", listOf(input), mode.name) {
                    language.analyze(request.text, enabledLanguage, mode, request.teacherWords) { event ->
                        if (event.mechanism == "GSC-CHART" && event.disposition == "INVOKED") {
                            chartCalls.incrementAndGet()
                            chartCallsOnThread.set(chartCallsOnThread.get() + 1)
                        }
                        val refs = if (event.mechanism == "GSC-INPUT" && event.inputs.isEmpty()) listOf(input) else event.inputs
                        trace.emit(event.mechanism, event.disposition, refs, event.output, event.reason, event.contentHash)
                    }
                }
                val goal = projected.goal
                val plan = projected.quantityPlan
                val projection = projected.projectionOccurrence
                if (projected.status != LanguageStatus.ACCEPT || projection == null) {
                    val status = if (projected.status == LanguageStatus.REJECT) "REJECTED" else "UNRESOLVED"
                    val memoryRef = if (status != "REJECTED" && "V1-EXACT" !in disabled) exactRecall?.invoke(request.text) else null
                    if (memoryRef != null) {
                        val ref = "v1-unverified:" + memoryRef
                        emit("V1-EXACT", "PRODUCED", listOf(input), ref, "EXACT_UNVERIFIED_REFERENCE")
                        emit("EVIDENCE-ATTACH", "CONSUMED", listOf(ref), reason = "CONTEXT_ONLY")
                        RunResult(status, reason = projected.reason, evidence = listOf(ref))
                    } else {
                        if (status != "REJECTED" && exactRecall != null && "V1-EXACT" !in disabled) {
                            emit("V1-EXACT", "NO_RESULT", listOf(input), reason = "NO_UNVERIFIED_EXACT_MATCH")
                        }
                        RunResult(status, reason = projected.reason)
                    }
                } else if (goal == null && plan == null) {
                    val proposition = projected.propositions.singleOrNull()
                    if (proposition == null) RunResult("UNRESOLVED", reason = "NO_UNAMBIGUOUS_ASSERTED_PROPOSITION")
                    else {
                        val view = listOf(proposition.kind.name, proposition.subject.text, proposition.complement.text).joinToString(":")
                        lastResult = artifactId("relation", proposition.scope.name, view)
                        emit("RELATION-VIEW", "PRODUCED", listOf(projection), lastResult, "READ_ONLY_SCOPE_" + proposition.scope.name)
                        if (proposition.scope == Scope.ASSERTED) RunResult("OK", view)
                        else RunResult("UNRESOLVED", reason = "NON_ASSERTED_PROPOSITION")
                    }
                } else {
                    val predicate = projected.events.firstOrNull { it.kind == StructureKind.TRANSFER }
                        ?.candidate?.predicate?.text?.trimEnd('了', '过', '着')
                    val references = if ("SC-STORE" in disabled || predicate.isNullOrEmpty()) emptyList()
                    else trace.within("SC-STORE", listOf(projection), "READ_ONLY_PREDICATE_LOOKUP") {
                        knowledge?.predicateReferences(predicate).orEmpty()
                    }
                    if (knowledge?.hasSemantic == true && "SC-STORE" !in disabled) {
                        for (ref in references) emit("SC-STORE", "PRODUCED", listOf(projection), ref, "AS_SRL_PREDICATE_REFERENCE")
                        if (references.isEmpty()) emit("SC-STORE", "NO_RESULT", listOf(projection), reason = "NO_LICENSED_PREDICATE_ROW")
                    }
                    val answer = if (goal != null) invokeFormal("ES-FORMAL", listOf(projection)) {
                        FormalKernel.math("-", goal.initial.toString(), goal.debit.toString(), goal.unit, onOperation = it)
                    } else {
                        executeQuantity(requireNotNull(plan), projection, disabled, trace).also {
                            lastResult = it.evidence.firstOrNull().orEmpty()
                        }
                    }
                    if (references.isNotEmpty()) emit("EVIDENCE-ATTACH", "CONSUMED", references, reason = "CONTEXT_ONLY")
                    answer.copy(evidence = answer.evidence + references)
                }
            }
          }
        }
        val deliveryInputs = (listOf(lastResult).filter(String::isNotEmpty) + result.evidence).distinct().ifEmpty { listOf(input) }
        emit("DELIVERY", "CONSUMED", deliveryInputs)
        emit("DELIVERY", "PRODUCED", deliveryInputs,
            artifactId("result", result.status, result.value, result.reason), result.reason)
        return result
    }

    companion object {
        private val mathGrammar = Regex("([+-]?\\d+(?:\\.\\d+)?)\\s*([+*/-])\\s*([+-]?\\d+(?:\\.\\d+)?)")
    }
}
