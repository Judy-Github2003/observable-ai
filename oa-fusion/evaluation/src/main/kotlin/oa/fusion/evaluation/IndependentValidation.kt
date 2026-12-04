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
            full.resources.chartAttempts == 0L -> "ZERO_BATCH_COUNTER_AND_NO_CHART_TRACE"
            full.resources.chartAttempts != null -> "BATCH_HAS_SEARCH"
            explicitZero -> "ZERO_TEXT_ONLY_LEGACY_RECEIPT"
            else -> "ZERO_NOT_PROVEN"
        }
        listOf(row.gold.id, row.gold.group, row.gold.expected, row.answer?.status, row.answer?.reason,
            row.correct, explicitZero, chartUsed, full.resources.chartAttempts, oracleProof)
    }
    writeTsv(out.resolve("D_D2_VALIDATION_RECEIPT.tsv"), listOf("id", "group", "expected", "actual_status",
        "actual_reason", "correct", "zero_search_receipt", "search_trace_detected", "batch_actual_chart_attempts", "observation"), checks)
}


internal fun freshValidationCases(): List<Case> {
    val names = listOf("任紫" to "白倩", "徐平" to "韩秋", "梁山" to "范嘉", "文𠮷" to "谭英")
    val goods = listOf("盒" to "墨水", "本" to "字典", "袋" to "栗子", "支" to "铅笔")
    val verbs = listOf("送","赠送","交给","给")
    return (0 until 24).flatMap { index ->
        val (actor, recipient) = names[index % names.size]
        val (unit, item) = goods[(index / names.size) % goods.size]
        val verb = verbs[(index + index / names.size) % verbs.size]
        val quantity = (103 + 29 * index).toString()
        val text = "$actor${verb}了$recipient$quantity$unit$item"
        val actorSize = actor.codePointCount(0, actor.length)
        val receiverSize = recipient.codePointCount(0, recipient.length)
        val subject = Part("actor",0,actorSize)
        val predicate = Part("predicate",actorSize,verb.length)
        val receiver = Part("recipient",actorSize+verb.length+1,receiverSize)
        val amount = Part("quantity",receiver.offset+receiver.length,quantity.length)
        val measure = Part("unit",amount.offset+amount.length,unit.length)
        val goodsPart = Part("item",measure.offset+measure.length,item.length)
        val correct = listOf(subject,receiver,amount,measure,goodsPart)
        val good = build(text,correct,predicate,"ASSERTED")
        val (label, changed) = when (index % 8) {
            0 -> "no_receiver" to build(text,correct - receiver,predicate,"ASSERTED")
            1 -> "unknown_role" to build(text,correct + measure.copy(label="invented"),predicate,"ASSERTED")
            2 -> "short_literal" to build(text,correct.map { if (it == amount) amount.copy(length=amount.length - 1) else it },predicate,"ASSERTED")
            3 -> "inverted_relation" to build(text,correct.map { if (it == subject) subject.copy(label="recipient") else if (it == receiver) receiver.copy(label="actor") else it },predicate,"ASSERTED")
            4 -> "forged_scope" to build(text,correct,predicate,"MODAL")
            5 -> "wrong_predicate_span" to build(text,correct,goodsPart,"ASSERTED")
            6 -> "crossing_span" to build(text,correct.map { if (it == receiver) receiver.copy(length=receiver.length+1) else it },predicate,"ASSERTED")
            else -> "out_of_bounds" to build(text,correct,predicate,"ASSERTED",end=goodsPart.offset+goodsPart.length+1)
        }
        listOf(
            Case("ND-$index","VALIDATE",good,"direct-valid","direct-$verb","EXACT","valid"),
            Case("ND2-$index","VALIDATE",changed,"mutation-$label","mutation-$label","REJECT_STRUCTURE",""),
        )
    }
}
