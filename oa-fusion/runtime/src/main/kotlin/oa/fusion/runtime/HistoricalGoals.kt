// Codex, 2026-12-04. Route typed ordinary requests into the historic IOC, numerical induction and strategy providers.
// Codex (/root/meta_x09), 2026-12-04. Enable opt-in stateful DMRV on the ordinary logic route.
package oa.fusion.runtime

import logic.e3.dmrv.DmrvAction
import logic.e3.dmrv.DmrvExample
import oa.fusion.kernel.HistoricalIoc
import oa.fusion.kernel.HistoricalProgramLearning
import oa.fusion.kernel.IocFact
import oa.fusion.kernel.HistoricalResearchKernel
import oa.fusion.kernel.ResearchRequest
import oa.fusion.kernel.X09StrategySession

private const val symbol = "[A-Za-z][A-Za-z0-9_-]{0,63}"
private const val number = "[+-]?[0-9]{1,32}(?:\\.[0-9]{1,32})?"
private val derive = Regex("derive ($symbol)\\(($symbol)\\)(?: with ($symbol))? from (.+)")
private val fact = Regex("($symbol)\\(($symbol)\\)=($number) ([A-Za-z0-9/]{1,16})")
private val fit = Regex("predict ([+-]?[0-9]{1,10}) from (.+)")
private val bits = Regex("synthesize bit\\(([0-9]{1,2})\\) from (.+)")

internal fun historicalGoal(
    request: RunRequest, disabled: Set<String>, input: String, trace: ExecutionTrace,
    x09: X09StrategySession? = null, runId: String = "",
): RunResult? {
    val text = request.text.trim()
    return when {
        request is RunRequest.Math && text.startsWith("derive ") -> iocGoal(text, disabled, input, trace)
        (request is RunRequest.Math || request is RunRequest.Code) && text.startsWith("predict ") -> pgGoal(text, disabled, input, trace)
        request is RunRequest.Logic && x09 != null && text.startsWith("strategy feedback") ->
            if ("DMRV-SELECT" in disabled) RunResult("REJECTED", reason = "X09_DISABLED")
            else x09Feedback(x09, text, input, trace)
        request is RunRequest.Logic && text.startsWith("synthesize ") -> bitGoal(text, disabled, input, trace, x09, runId)
        else -> null
    }
}

private fun iocGoal(text: String, disabled: Set<String>, input: String, trace: ExecutionTrace): RunResult {
    val request = derive.matchEntire(text) ?: return RunResult("REJECTED", reason = "IOC_GOAL_SYNTAX")
    if ("IOC-REG" in disabled) return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
    val facts = request.groupValues[4].split(';').mapIndexed { index, item ->
        val observed = fact.matchEntire(item.trim()) ?: return RunResult("REJECTED", reason = "IOC_FACT_SYNTAX")
        IocFact(observed.groupValues[1], observed.groupValues[2], observed.groupValues[3], observed.groupValues[4], "fact-$index")
    }
    if (facts.size > 32) return RunResult("RESOURCE_LIMIT", reason = "IOC_FACT_BUDGET")
    val bindings = facts.associate { row ->
        val ref = artifactId("hypothetical-fact", row.toString())
        trace.emit("IOC-FACT-PORT", "PRODUCED", listOf(input), ref, "REQUEST_SCOPE_ONLY")
        row.evidence to ref
    }
    return trace.within("IOC-REG", listOf(input), "BOUNDED_VERSIONED_METHOD_RESOLUTION") {
        val answer = HistoricalIoc.solve(request.groupValues[1], request.groupValues[2], facts,
            shape = request.groupValues[3].ifBlank { null })
        val utilized = answer.evidence.map(bindings::getValue).distinct()
        val artifact = artifactId("ioc-verdict", answer.status, answer.value, answer.unit, answer.reason)
        if (utilized.isNotEmpty()) trace.emit("IOC-REG", "CONSUMED", utilized, reason = answer.methods.joinToString(","))
        trace.emit("IOC-REG", if (answer.status == "SUCCESS") "PRODUCED" else "NO_RESULT", listOf(input) + utilized,
            artifact, "status=${answer.status}|methods=" + answer.methods.joinToString(","))
        when (answer.status) {
            "SUCCESS" -> RunResult("OK", listOf(answer.value, answer.unit).filter(String::isNotBlank).joinToString(" "), evidence = listOf(artifact))
            "TYPE_MISMATCH" -> RunResult("REJECTED", reason = answer.status, evidence = listOf(artifact))
            else -> RunResult("UNRESOLVED", reason = answer.status, evidence = listOf(artifact))
        }
    }
}

private fun pgGoal(text: String, disabled: Set<String>, input: String, trace: ExecutionTrace): RunResult {
    val request = fit.matchEntire(text) ?: return RunResult("REJECTED", reason = "NUMERIC_GOAL_SYNTAX")
    if ("PG-LEARN" in disabled) return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
    val probe = request.groupValues[1].toLong()
    val observations = linkedMapOf<Long, Long>()
    for (entry in request.groupValues[2].split(',')) {
        val pair = entry.trim().split(':').map { it.toLongOrNull() }
        if (pair.size != 2 || pair[0] == null || pair[1] == null || observations.putIfAbsent(pair[0]!!, pair[1]!!) != null)
            return RunResult("REJECTED", reason = "NUMERIC_OBSERVATION_SYNTAX")
    }
    if (probe in observations || probe !in -HistoricalProgramLearning.maxInput..HistoricalProgramLearning.maxInput)
        return RunResult("REJECTED", reason = "NUMERIC_PROBE_NOT_HELD_OUT")
    return trace.within("PG-LEARN", listOf(input), "REQUEST_LOCAL_INDUCTION") {
        val actual = HistoricalProgramLearning.induce(observations, ((0L..9L).toList() + observations.keys + probe).distinct())
        val program = actual.program
        val model = artifactId("pg-model", actual.status, program.toString(), actual.nextQuery.toString())
        trace.emit("PG-LEARN", if (program == null) "NO_RESULT" else "PRODUCED", listOf(input), model,
            "remaining=${actual.candidateCount}|next=${actual.nextQuery}")
        if (program == null) return@within RunResult("UNRESOLVED", reason = actual.status, evidence = listOf(model))
        val value = program.predict(probe).toString()
        val prediction = artifactId("pg-result", model, probe.toString(), value)
        trace.emit("PG-EXECUTE", "CONSUMED", listOf(model), prediction, "REQUEST_LOCAL_MODEL")
        RunResult("OK", value, evidence = listOf(prediction))
    }
}

private fun bitGoal(
    text: String, disabled: Set<String>, input: String, trace: ExecutionTrace,
    x09: X09StrategySession?, runId: String,
): RunResult {
    val request = bits.matchEntire(text) ?: return RunResult("REJECTED", reason = "FINITE_BIT_GOAL_SYNTAX")
    val observations = request.groupValues[2].split(',').map { raw ->
        val pair = raw.trim().split(':')
        val number = pair.getOrNull(0)?.toIntOrNull()
        val label = pair.getOrNull(1)?.toBooleanStrictOrNull()
        if (pair.size != 2 || number == null || label == null || number !in 0..15) return RunResult("REJECTED", reason = "BIT_OBSERVATION_SYNTAX")
        DmrvExample(number, label)
    }
    val contextual = "DMRV-SELECT" !in disabled
    if (x09 != null && contextual)
        return x09BitGoal(x09, runId, request.groupValues[1].toInt(), observations, disabled, input, trace)
    val strategy = if (contextual) ResearchRequest.Strategy.Empirical(true) else ResearchRequest.Strategy.Fixed(DmrvAction.ADD_BINARY)
    val route = if (contextual) "DMRV-SELECT" else "FIXED-BINARY-STRATEGY"
    return trace.within(route, listOf(input), "BOUNDED_PROGRAM_SYNTHESIS") {
        val answer = HistoricalResearchKernel.evaluate(ResearchRequest.Synthesis(request.groupValues[1].toInt(), observations, strategy),
            disabled - "DMRV-SELECT")
        val verdict = artifactId("bit-verdict", answer.result.value, answer.result.reason, answer.evidence["action"].orEmpty())
        val chosen = answer.evidence["action"]
        if (chosen != null) trace.emit(route, "CONSUMED", listOf(input), reason = "search_space=$chosen")
        trace.emit(route, if (answer.result.status == "OK") "PRODUCED" else "NO_RESULT", listOf(input), verdict,
            "candidates=" + answer.evidence["candidate_count"].orEmpty())
        RunResult(answer.result.status, answer.result.value, answer.result.reason, listOf(verdict))
    }
}
