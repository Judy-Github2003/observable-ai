// Codex, 2026-12-04. Resolve typed requests against active, matching capability versions.
package oa.fusion.runtime

import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.FormalResult

internal data class PredicateGoal(val purpose: String, val fields: Map<String, String>)

internal val identifier = Regex("[A-Za-z][A-Za-z0-9_-]{0,31}")
private val feature = Regex("[A-Za-z0-9_.+-]{1,32}")

internal fun bindFields(input: String): Map<String, String>? {
    if (input.isBlank()) return emptyMap()
    val parts = input.split(',')
    if (parts.size > 8) return null
    return buildMap {
        for (field in parts) {
            val pieces = field.split('=', limit = 2).map(String::trim)
            if (pieces.size != 2 || !identifier.matches(pieces[0]) || !feature.matches(pieces[1]) || pieces[0] in this) return null
            put(pieces[0], pieces[1])
        }
    }
}

internal fun predicatePrefix(request: RunRequest): String? = when (request) {
    is RunRequest.Math -> "indicator "
    is RunRequest.Logic -> "query "
    is RunRequest.Code -> "return "
    else -> null
}

private val invocation = Regex("([A-Za-z][A-Za-z0-9_-]{0,31})\\(([^()]*)\\)")

internal fun parseGoal(argument: String): PredicateGoal? {
    val invocation = invocation.matchEntire(argument.trim()) ?: return null
    return PredicateGoal(invocation.groupValues[1], bindFields(invocation.groupValues[2]) ?: return null)
}

internal fun resolveGoal(goal: PredicateGoal, numeric: Boolean, learner: LearnedKernel?, disabled: Set<String>,
                         input: String, trace: ExecutionTrace): RunResult {
    val typed = artifactId("typed-predicate", goal.purpose, goal.fields.toSortedMap().toString())
    trace.emit("TYPED-GOAL", "PRODUCED", listOf(input), typed)
    if (learner == null || "CAPABILITY-SEARCH" in disabled || "B0-REG" in disabled || "ES-FORMAL" in disabled) {
        trace.emit("CAPABILITY-SEARCH", "NO_RESULT", listOf(typed), reason = "CAPABILITY_SEARCH_UNAVAILABLE")
        return RunResult("UNRESOLVED", reason = "CAPABILITY_SEARCH_UNAVAILABLE")
    }
    return trace.within("CAPABILITY-SEARCH", listOf(typed)) {
        val inventory = learner.discover(goal.purpose)
        if (inventory.truncated) {
            trace.emit("CAPABILITY-SEARCH", "NO_RESULT", listOf(typed), reason = "CAPABILITY_INVENTORY_BUDGET")
            return@within RunResult("RESOURCE_LIMIT", reason = "CAPABILITY_INVENTORY_BUDGET")
        }
        val candidates = inventory.candidates.map { candidate ->
            val item = artifactId("capability-version", candidate.id, candidate.version.toString(), candidate.contentHash)
            trace.emit("CAPABILITY-SNAPSHOT", "PRODUCED", listOf(typed), item,
                "revision=${inventory.revision}|origin=${candidate.origin}", version = candidate.version.toString())
            val matches = goal.fields.keys == candidate.schema.keys &&
                goal.fields.all { (field, value) -> value in candidate.schema.getValue(field) }
            trace.emit("PLAN-BIND", if (matches) "CONSUMED" else "REJECTED", listOf(typed, item),
                reason = if (matches) "TYPED_DOMAIN_BOUND" else "INCOMPATIBLE_DOMAIN_OR_PRECONDITION")
            Triple(candidate, item, matches)
        }
        val bound = candidates.filter { it.third }
        if (bound.isEmpty()) {
            trace.emit("CAPABILITY-SEARCH", "NO_RESULT", listOf(typed), reason = "NO_MATCHING_CAPABILITY")
            return@within RunResult("UNRESOLVED", reason = "NO_MATCHING_CAPABILITY")
        }
        if (bound.map { it.first.contentHash }.distinct().size > 1) {
            trace.emit("PLAN-SELECT", "REJECTED", bound.map { it.second }, reason = "COMPETING_CAPABILITIES")
            return@within RunResult("UNRESOLVED", reason = "COMPETING_CAPABILITIES")
        }
        val (candidate, pin) = bound.first()
        val selection = artifactId("selected-plan", typed, pin)
        trace.emit("PLAN-SELECT", "PRODUCED", listOf(typed) + bound.map { it.second }, selection, "EQUIVALENT_CONTENT_PIN")
        val permitted = artifactId("capability-permit", pin, typed)
        trace.emit("B0-REG", "PRODUCED", listOf(selection, pin), permitted, "ACTIVE_SNAPSHOT_RECHECK_REQUIRED")
        trace.within("B0-INTERPRET", listOf(permitted)) {
            val macro = if ("SD-LGG" in disabled) null else learner.tryStructural(candidate, goal.fields)
            val interpreterInput = if (macro == null) permitted else {
                val specialized = artifactId("sd-specialization", macro.patternHash, macro.sourceRuleHashes.joinToString(","))
                trace.emit("SD-LGG", "CONSUMED", listOf(permitted), reason = "VALIDATED_SPECIALIZATION")
                trace.emit("SD-LGG", "PRODUCED", listOf(permitted), specialized,
                    "sources=" + macro.sourceRuleHashes.joinToString(","))
                specialized
            }
            val result = if (macro == null) learner.call(candidate.id, candidate.version, goal.fields, candidate.contentHash)
            else FormalResult("OK", requireNotNull(macro.value).toString(), capabilityHash = candidate.contentHash)
            if (result.status != "OK") {
                trace.emit("B0-REG", "REJECTED", listOf(permitted), reason = result.reason)
                RunResult(result.status, result.value, result.reason)
            } else {
                val value = if (numeric) if (result.value == "true") "1" else "0" else result.value
                val execution = artifactId("capability-result", pin, typed, value)
                trace.emit("B0-INTERPRET", "PRODUCED", listOf(interpreterInput), execution,
                    "content=${candidate.contentHash}", version = candidate.version.toString())
                val evidence = if (result.value != "true" || "E3-ADAPTER" in disabled) emptyList() else {
                    trace.within("E3-ADAPTER", listOf(execution), "AUTHENTICATED_POSITIVE_EXECUTION") {
                        val receipt = learner.issueExecutionEvidence(candidate, goal.fields)
                        if (receipt == null) emptyList() else {
                            val fact = artifactId("verified-execution", receipt.executionDigest)
                            trace.emit("E3-ADAPTER", "PRODUCED", listOf(execution, pin), fact, receipt.sourceRef)
                            trace.emit("EVIDENCE-ATTACH", "CONSUMED", listOf(fact), reason = "POSITIVE_EXECUTION_PROVENANCE")
                            listOf(fact)
                        }
                    }
                }
                RunResult("OK", value, evidence = listOf(execution) + evidence)
            }
        }
    }
}
