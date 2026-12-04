// Codex, 2026-12-04. Independent structural references and mutations for the real parser-free validator.
package oa.fusion.evaluation

import java.nio.file.Path

private data class Part(val label: String, val offset: Int, val length: Int) {
    override fun toString(): String = "$label:$offset:${offset + length}"
}

private fun build(
    text: String, candidate: List<Part>, predicate: Part, scope: String,
    start: Int = 0, end: Int = text.codePointCount(0, text.length),
): String = "$text|TRANSFER|$scope|$start:$end|${predicate.offset}:${predicate.offset + predicate.length}|${candidate.joinToString(",")}"

internal fun independentValidationCases(): List<Case> {
    // Reference author works from a typed event layout. No student tokenization, rule IDs, or span extraction enters this function.
    val names = listOf("牧雨" to "童兰", "常海" to "程川", "温竹" to "陆真", "方亭" to "于青")
    val items = listOf("苹果", "梨", "竹签", "软糖")
    val results = mutableListOf<Case>()
    for (index in 1..24) {
        val (actor, recipient) = names[(index - 1) % names.size]
        val quantity = (index + 2).toString()
        val unit = "个"
        val item = items[((index - 1) / names.size) % items.size]
        val str = "${actor}给了$recipient$quantity$unit$item"
        val subject = Part("actor", 0, actor.length)
        val predicate = Part("predicate", actor.length, 1)
        val receiver = Part("recipient", actor.length + 2, recipient.length)
        val count = Part("quantity", receiver.offset + receiver.length, quantity.length)
        val scale = Part("unit", count.offset + count.length, unit.length)
        val objectPart = Part("item", scale.offset + scale.length, item.length)
        val refs = listOf(subject, receiver, count, scale, objectPart)
        val suffix = index.toString().padStart(2, '0')
        results += Case("D-$suffix", "VALIDATE", build(str, refs, predicate, "ASSERTED"),
            "independent-valid", "valid-${items.indexOf(item)}", "EXACT", "valid")
        val mutation = (index - 1) % 8
        val (label, changed) = when (mutation) {
            0 -> "missing_recipient" to build(str, refs.filterNot { it.label == "recipient" }, predicate, "ASSERTED")
            1 -> "duplicate_actor" to build(str, refs + receiver.copy(label = "actor"), predicate, "ASSERTED")
            2 -> "overlapping_recipient" to build(str, refs.map { if (it == receiver) subject.copy(label = receiver.label) else it }, predicate, "ASSERTED")
            3 -> "role_swap" to build(str, refs.map { if (it == receiver) receiver.copy(label = "actor") else if (it == subject) subject.copy(label = "recipient") else it },
                predicate, "ASSERTED")
            4 -> "conflicting_scope" to build(str, refs, predicate, "NEGATED")
            5 -> "non_classifier" to build(str, refs.map { if (it == scale) predicate.copy(label = "unit") else it }, predicate, "ASSERTED")
            6 -> "missing_quantity" to build(str, refs.filterNot { it.label == "quantity" }, predicate, "ASSERTED")
            else -> "invalid_span" to build(str, refs, predicate, "ASSERTED", 0, str.length + 1)
        }
        results += Case("D2-$suffix", "VALIDATE", changed, "mutation-$label", "mutation-$label", "REJECT_STRUCTURE", "")
    }
    return results
}

internal fun writeValidationAudit(out: Path, full: ArmResult) {
    val events = full.events.groupBy { it.run }
    val checks = full.observations.values.asSequence().map { row ->
        val linked = events[row.gold.id].orEmpty()
        val chartUsed = linked.any { it.mechanism == "GSC-CHART" && it.phase in setOf("INVOKED", "PRODUCED", "CONSUMED") }
        val explicitZero = linked.any { it.mechanism == "GSC-VALID" && it.reason.contains("search_attempts=0|") }
        val oracleProof = when {
            chartUsed -> "UNEXPECTED_SEARCH"
            explicitZero -> "ZERO_EXPLICIT_AND_NO_CHART_TRACE"
            else -> "ZERO_NOT_PROVEN"
        }
        listOf(row.gold.id, row.gold.group, row.gold.expected, row.answer?.status, row.answer?.reason,
            row.correct, explicitZero, chartUsed, oracleProof)
    }
    writeTsv(out.resolve("D_D2_VALIDATION_RECEIPT.tsv"), listOf("id", "group", "expected", "actual_status",
        "actual_reason", "correct", "zero_search_receipt", "search_trace_detected", "observation"), checks)
}

