// Codex, 2026-12-04. Integrate language projection, actual shared formal calculation and FDA edges.
package oa.fusion.runtime

import oa.fusion.kernel.FormalKernel
import oa.fusion.kernel.FormalResult
import oa.fusion.kernel.HistoricalResearchKernel
import oa.fusion.kernel.LearnedKernel
import oa.fusion.language.LanguageRuntime
import oa.fusion.language.LanguageStatus
import oa.fusion.language.LexicalPort
import oa.fusion.language.StructureKind
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.HexFormat

enum class Domain { MATH, LOGIC, CODE, SEMANTIC, VALIDATE }

sealed interface RunRequest {
    val text: String
    data class Math(override val text: String) : RunRequest
    data class Logic(override val text: String) : RunRequest
    data class Code(override val text: String) : RunRequest
    data class Semantic(override val text: String) : RunRequest
    data class Validate(override val text: String) : RunRequest

    companion object {
        fun of(domain: Domain, text: String): RunRequest = when (domain) {
            Domain.MATH -> Math(text)
            Domain.LOGIC -> Logic(text)
            Domain.CODE -> Code(text)
            Domain.SEMANTIC -> Semantic(text)
            Domain.VALIDATE -> Validate(text)
        }
    }
}

data class RunResult(val status: String, val value: String = "", val reason: String = "", val evidence: List<String> = emptyList())
data class TraceEvent(val runId: String, val sequence: Int, val mechanism: String, val version: String,
                      val event: String, val inputs: List<String>, val output: String, val reason: String)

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
                     private val exactRecall: ((String) -> String?)? = null) {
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
        var sequence = 0
        var lastResult = ""
        fun emit(mechanism: String, event: String, inputs: List<String>, output: String = "", reason: String = "") {
            observer(TraceEvent(runId, ++sequence, mechanism, "oa-fusion-01-v1", event, inputs, output, reason))
        }
        emit("INPUT", "PRODUCED", emptyList(), input)
        fun invokeFormal(mechanism: String, inputs: List<String>, action: () -> FormalResult): RunResult {
            if (mechanism in disabled || "ES-FORMAL" in disabled) {
                emit(mechanism, "NO_RESULT", inputs, reason = "MECHANISM_DISABLED")
                return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
            }
            emit(mechanism, "CONSUMED", inputs)
            val answer = action()
            for (actual in answer.mechanisms.sorted()) {
                if (actual != mechanism) emit(actual, "CONSUMED", inputs, reason = "KERNEL_EXECUTION_WITNESS")
            }
            lastResult = artifactId("formal", answer.status, answer.value, answer.reason)
            emit(mechanism, if (answer.status == "OK") "PRODUCED" else "NO_RESULT", inputs, lastResult, answer.reason)
            return RunResult(answer.status, answer.value, answer.reason)
        }

        val result = when (request) {
            is RunRequest.Math -> {
                val parts = mathGrammar.matchEntire(request.text.trim())?.groupValues
                if (parts == null) RunResult("REJECTED", reason = "MATH_SYNTAX")
                else invokeFormal("ES-FORMAL", listOf(input)) { FormalKernel.math(parts[2], parts[1], parts[3]) }
            }
            is RunRequest.Logic -> invokeFormal("FORMAL-LOGIC", listOf(input)) { FormalKernel.logic(request.text) }
            is RunRequest.Code -> invokeFormal("FORMAL-CODE", listOf(input)) { FormalKernel.code(request.text) }
            is RunRequest.Validate -> {
                val verdict = try {
                    val reference = externalReference(request.text)
                    val proof = language.validate(reference.text, reference.candidate)
                    if (proof.accepted) RunResult("OK", "valid") else RunResult("REJECTED", reason = proof.reason)
                } catch (invalid: IllegalArgumentException) {
                    RunResult("REJECTED", reason = invalid.message ?: "REFERENCE_FORMAT")
                }
                lastResult = artifactId("validation", verdict.status, verdict.reason)
                emit("GSC-VALID", if (verdict.status == "OK") "PRODUCED" else "REJECTED", listOf(input), lastResult,
                    "search_attempts=0|" + verdict.reason)
                verdict
            }
            is RunRequest.Semantic -> {
                var producedGoal = ""
                val projected = language.analyze(request.text, enabledLanguage) { event ->
                    val output = event.output
                    when (event.disposition) {
                        "PRODUCED" -> {
                            if (event.inputs.isNotEmpty()) emit(event.mechanism, "CONSUMED", event.inputs)
                            emit(event.mechanism, "PRODUCED", event.inputs, output)
                        }
                        "CONSUMED" -> {
                            emit(event.mechanism, "CONSUMED", event.inputs)
                            if (output.isNotEmpty()) emit(event.mechanism, "PRODUCED", event.inputs, output)
                        }
                        else -> emit(event.mechanism, event.disposition, event.inputs, output)
                    }
                    if (event.mechanism == "L2G-BRIDGE" && event.disposition in setOf("PRODUCED", "CONSUMED")) producedGoal = output
                }
                val goal = projected.goal
                if (projected.status != LanguageStatus.ACCEPT || goal == null) {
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
                } else {
                    val assignment = artifactId("goal", goal.owner, goal.item, goal.unit, goal.initial.toString(), goal.debit.toString())
                    if (producedGoal.isNotEmpty()) emit("GOAL-PROJECTION", "CONSUMED", listOf(producedGoal))
                    emit("GOAL-PROJECTION", "PRODUCED", listOf(producedGoal).filter(String::isNotEmpty), assignment, "VALIDATED_QUANTITY_GOAL")
                    val predicate = projected.events.firstOrNull { it.kind == StructureKind.TRANSFER }
                        ?.candidate?.predicate?.text?.trimEnd('了', '过', '着')
                    val references = if ("SC-STORE" in disabled || predicate.isNullOrEmpty()) emptyList()
                    else knowledge?.predicateReferences(predicate).orEmpty()
                    if (knowledge?.hasSemantic == true && "SC-STORE" !in disabled) {
                        for (ref in references) emit("SC-STORE", "PRODUCED", listOf(assignment), ref, "AS_SRL_PREDICATE_REFERENCE")
                        if (references.isEmpty()) emit("SC-STORE", "NO_RESULT", listOf(assignment), reason = "NO_LICENSED_PREDICATE_ROW")
                    }
                    val answer = invokeFormal("ES-FORMAL", listOf(assignment)) {
                        FormalKernel.math("-", goal.initial.toString(), goal.debit.toString(), goal.unit)
                    }
                    if (references.isNotEmpty()) emit("EVIDENCE-ATTACH", "CONSUMED", references, reason = "CONTEXT_ONLY")
                    answer.copy(evidence = references)
                }
            }
        }
        if (lastResult.isNotEmpty()) emit("DELIVERY", "CONSUMED", listOf(lastResult))
        emit("DELIVERY", "PRODUCED", listOf(lastResult).filter(String::isNotEmpty) + result.evidence,
            artifactId("result", result.status, result.value, result.reason), result.reason)
        return result
    }

    companion object {
        private val mathGrammar = Regex("([+-]?\\d+(?:\\.\\d+)?)\\s*([+*/-])\\s*([+-]?\\d+(?:\\.\\d+)?)")
    }
}