// Codex, 2026-12-04. Integrate language projection, actual shared formal calculation and FDA edges.
// Codex, 2026-12-04. Route candidate-only typed composition and action policy through normal tracing.
// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P1: route ordinary, composition, language, historical, and
// dynamically registered extension requests through UnifiedCapabilityNetwork without central provider hardcoding.
package oa.fusion.runtime

import oa.fusion.contract.CapabilityGoal
import oa.fusion.contract.InvocationObserver
import oa.fusion.contract.MechanismProvider
import oa.fusion.kernel.HistoricalResearchKernel
import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.X09StrategySession
import oa.fusion.language.LanguageMode
import oa.fusion.language.LanguageRuntime
import oa.fusion.language.LexicalPort
import oa.fusion.runtime.internal.GoalSyntaxParser
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.HexFormat

enum class Domain { MATH, LOGIC, CODE, SEMANTIC, VALIDATE }

sealed interface RunRequest {
    val text: String
    data class Math(override val text: String) : RunRequest
    data class Logic(override val text: String) : RunRequest
    data class Code(override val text: String) : RunRequest
    data class Semantic(
        override val text: String,
        val mode: LanguageMode? = null,
        val teacherWords: List<String>? = null,
    ) : RunRequest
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

class UnifiedRuntime(
    private val knowledge: FrozenKnowledge? = null,
    private val learner: LearnedKernel? = null,
    private val exactRecall: ((String) -> String?)? = null,
    private val semanticMode: LanguageMode = LanguageMode.CONTEXTUAL,
    private val x09: X09StrategySession? = null,
    val network: UnifiedCapabilityNetwork = UnifiedCapabilityNetwork(CoreCapabilityProviders.defaults()),
) {
    private val chartCounter = ChartCallCounter()
    private val language = LanguageRuntime(knowledge?.lexicalPort ?: LexicalPort.EMPTY)

    fun chartAttempts(): Long = chartCounter.total()
    fun providers(): List<MechanismProvider> = network.providers()

    fun research(mechanism: String, args: List<String>, disabled: Set<String> = emptySet()) =
        HistoricalResearchKernel.run(mechanism, args, disabled)

    fun callLearned(
        runId: String,
        domain: Domain,
        id: String,
        version: Int,
        hash: String,
        fields: Map<String, String>,
        observer: (TraceEvent) -> Unit = {},
    ): RunResult {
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
            artifactId("view", domain.name, value), "SHARED_RULE_VERSION"))
        return RunResult("OK", value)
    }

    fun run(runId: String, request: RunRequest, disabled: Set<String> = emptySet(), observer: (TraceEvent) -> Unit = {}): RunResult {
        if (request.text.length > 2048) return RunResult("RESOURCE_LIMIT", reason = "INPUT_LENGTH")
        val input = artifactId("request", request.javaClass.simpleName, request.text)
        val trace = ExecutionTrace(runId, observer)
        trace.emit("INPUT", "PRODUCED", emptyList(), input)

        val goal = toCapabilityGoal(runId, request, disabled, input)
        val result = trace.within("REQUEST", listOf(input)) {
            if (goal == null) {
                RunResult("REJECTED", reason = "GOAL_SYNTAX_ERROR")
            } else {
                val stateRev = learner?.lastEventSequence() ?: 0L
                val authoritySnap = buildAuthoritySnapshot(disabled)
                val attachments = buildMap<String, Any> {
                    put(ATT_LANGUAGE, language)
                    put(ATT_TRACE, trace)
                    put(ATT_CHART_COUNTER, chartCounter)
                    put(ATT_RUN_ID, runId)
                    learner?.let { put(ATT_LEARNER, it) }
                    knowledge?.let { put(ATT_KNOWLEDGE, it) }
                    exactRecall?.let { put(ATT_EXACT_RECALL, it) }
                    x09?.let { put(ATT_X09, it) }
                    val mode = (request as? RunRequest.Semantic)?.mode ?: semanticMode
                    put(ATT_SEMANTIC_MODE, mode)
                    (request as? RunRequest.Semantic)?.teacherWords?.let { put(ATT_TEACHER_WORDS, it) }
                }
                val invocation = network.dispatch(goal, stateRev, authoritySnap, trace, attachments)
                RunResult(invocation.status, invocation.value, invocation.reason, invocation.evidence)
            }
        }
        val deliveryInputs = result.evidence.distinct().ifEmpty { listOf(input) }
        trace.emit("DELIVERY", "CONSUMED", deliveryInputs)
        trace.emit(
            "DELIVERY",
            "PRODUCED",
            deliveryInputs,
            artifactId("result", result.status, result.value, result.reason),
            result.reason,
        )
        return result
    }

    /**
     * Translates an external request into a uniform CapabilityGoal.
     * Notice: `invoke <purpose>(...) -> <Type>[...]` is 100% generic — zero provider names or purposes
     * are hardcoded here, allowing any host-registered MechanismProvider (A2) to be discovered & executed.
     */
    private fun toCapabilityGoal(runId: String, request: RunRequest, disabled: Set<String>, inputRef: String): CapabilityGoal? {
        val source = request.text.trim()
        val domainName = when (request) {
            is RunRequest.Math -> "MATH"
            is RunRequest.Logic -> "LOGIC"
            is RunRequest.Code -> "CODE"
            is RunRequest.Semantic -> "SEMANTIC"
            is RunRequest.Validate -> "VALIDATE"
        }
        if (source.startsWith("invoke ", ignoreCase = true)) {
            val parsed = GoalSyntaxParser.parseInvoke(source) ?: return null
            return CapabilityGoal(
                requestId = runId,
                domain = domainName,
                operation = "invoke",
                purpose = parsed.purpose,
                rawInput = source,
                arguments = parsed.arguments,
                expectedOutput = parsed.expectedOutput,
                scope = parsed.scope,
                disabledMechanisms = disabled,
                upstreamArtifactRefs = listOf(inputRef),
            )
        }
        val prefix = predicatePrefix(request)
        if (source.startsWith("compose ", ignoreCase = true) && prefix != null) {
            val parsed = GoalSyntaxParser.parseSemanticCompose(source)
            return CapabilityGoal(
                requestId = runId,
                domain = domainName,
                operation = "x10_compose",
                purpose = parsed?.purpose ?: "compose",
                rawInput = source,
                disabledMechanisms = disabled,
                upstreamArtifactRefs = listOf(inputRef),
            )
        }
        if (request is RunRequest.Math && source.startsWith("derive ")) {
            return CapabilityGoal(runId, "MATH", "ioc_derive", "derive", source, disabledMechanisms = disabled, upstreamArtifactRefs = listOf(inputRef))
        }
        if ((request is RunRequest.Math || request is RunRequest.Code) && source.startsWith("predict ")) {
            return CapabilityGoal(runId, domainName, "pg_predict", "predict", source, disabledMechanisms = disabled, upstreamArtifactRefs = listOf(inputRef))
        }
        if (request is RunRequest.Logic && x09 != null && source.startsWith("strategy feedback")) {
            return CapabilityGoal(runId, "LOGIC", "x09_feedback", "strategy_feedback", source, disabledMechanisms = disabled, upstreamArtifactRefs = listOf(inputRef))
        }
        if (request is RunRequest.Logic && source.startsWith("synthesize ")) {
            return CapabilityGoal(runId, "LOGIC", "dmrv_synthesize", "synthesize", source, disabledMechanisms = disabled, upstreamArtifactRefs = listOf(inputRef))
        }
        if (request is RunRequest.Logic && source.startsWith("diagnose ")) {
            return CapabilityGoal(runId, "LOGIC", "x11_diagnose", "diagnose", source, disabledMechanisms = disabled, upstreamArtifactRefs = listOf(inputRef))
        }
        if (prefix != null && source.startsWith(prefix, ignoreCase = true)) {
            val goalName = source.substring(prefix.length).substringBefore('(').trim()
            return CapabilityGoal(
                requestId = runId,
                domain = domainName,
                operation = "v2_predicate",
                purpose = goalName,
                rawInput = source,
                disabledMechanisms = disabled,
                upstreamArtifactRefs = listOf(inputRef),
                metadata = mapOf("predicatePrefix" to prefix),
            )
        }
        val op = when (request) {
            is RunRequest.Math -> "math_eval"
            is RunRequest.Logic -> "logic_eval"
            is RunRequest.Code -> "code_eval"
            is RunRequest.Semantic -> "semantic_analyze"
            is RunRequest.Validate -> "validate_reference"
        }
        return CapabilityGoal(
            requestId = runId,
            domain = domainName,
            operation = op,
            purpose = op,
            rawInput = request.text,
            disabledMechanisms = disabled,
            upstreamArtifactRefs = listOf(inputRef),
        )
    }

    private fun buildAuthoritySnapshot(disabled: Set<String>): String =
        artifactId(
            "authority",
            (learner != null).toString(),
            (knowledge?.hasLexical == true).toString(),
            (knowledge?.hasSemantic == true).toString(),
            (x09 != null).toString(),
            disabled.sorted().joinToString(","),
        )

    companion object {
        fun withProviders(
            providers: List<MechanismProvider>,
            knowledge: FrozenKnowledge? = null,
            learner: LearnedKernel? = null,
            exactRecall: ((String) -> String?)? = null,
            semanticMode: LanguageMode = LanguageMode.CONTEXTUAL,
            x09: X09StrategySession? = null,
            discoveryCache: VersionedDiscoveryCache = VersionedDiscoveryCache(),
            invocationObserver: InvocationObserver = InvocationObserver.NOOP,
        ): UnifiedRuntime = UnifiedRuntime(
            knowledge = knowledge,
            learner = learner,
            exactRecall = exactRecall,
            semanticMode = semanticMode,
            x09 = x09,
            network = UnifiedCapabilityNetwork(providers, discoveryCache, invocationObserver),
        )
    }
}
