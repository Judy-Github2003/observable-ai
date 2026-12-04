// Codex, 2026-12-04. Read-only replay of the identical previous frozen grading set.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.createDirectories

internal fun compareFrozen(
    java: Path, baseline: Path, candidate: Path, frozen: Path, out: Path, timeout: Long, commonArgs: List<String>,
) {
    validateFreeze(frozen, panels)
    require(Files.notExists(out)) { "Use a fresh baseline comparison directory" }
    require(listOf(java, baseline, candidate).all(Files::isRegularFile))
    val artifactHashes = listOf(sha256(baseline), sha256(candidate))
    val old = EvaluationRun(java, baseline, frozen, out, timeout, commonArgs)
    val revised = EvaluationRun(java, candidate, frozen, out, timeout, commonArgs)
    out.createDirectories()
    val captured = panels.associateWith { panel ->
        Files.createDirectory(out.resolve(panel))
        old.capture(panel, Arm("baseline")) to revised.capture(panel, Arm("revised"))
    }
    // The historical artifacts, source determinants, and gold stay outside both child working directories.
    check(listOf(sha256(baseline), sha256(candidate)) == artifactHashes) { "Student artifacts changed during paired replay" }
    validateFreeze(frozen, panels)
    val summary = mutableListOf<List<Any?>>()
    for ((panel, captures) in captured) {
        val left = old.grade(panel, captures.first)
        val right = revised.grade(panel, captures.second)
        val dir = out.resolve(panel)
        val pairs = left.observations.values.map { before -> before to right.observations.getValue(before.gold.id) }
        val measurable = left.measurable && right.measurable
        val differences = pairs.filter { (one, two) -> one.answer?.copy(time = null) != two.answer?.copy(time = null) }
        val gains = pairs.count { (one, two) -> !one.correct && two.correct }
        val losses = pairs.count { (one, two) -> one.correct && !two.correct }
        val ci = if (measurable) numMeasure(pairs, { it.first.gold.cluster }) {
            (if (it.second.correct) 1.0 else 0.0) - (if (it.first.correct) 1.0 else 0.0)
        } else null
        summary += listOf(panel, pairs.size, left.status, right.status,
            left.observations.values.count { it.correct }.takeIf { left.measurable },
            right.observations.values.count { it.correct }.takeIf { right.measurable },
            gains.takeIf { measurable }, losses.takeIf { measurable }, differences.size.takeIf { measurable },
            ci?.first, ci?.second, left.wallMillis, right.wallMillis)
        writeTsv(dir.resolve("PAIRED_CASES.tsv"), listOf("id","domain","group","expected","baseline_status","baseline_value",
            "baseline_reason","baseline_ok","revised_status","revised_value","revised_reason","revised_ok","change"),
            pairs.asSequence().map { (before, after) ->
                val a = before.answer
                val b = after.answer
                val change = when {
                    !measurable -> "UNMEASURED"
                    !before.correct && after.correct -> "GAIN"
                    before.correct && !after.correct -> "REGRESSION"
                    a?.copy(time = null) == b?.copy(time = null) -> "SAME"
                    else -> "STATUS_VALUE_OR_REASON_CHANGED"
                }
                listOf(before.gold.id,before.gold.domain,before.gold.group,before.gold.expected,a?.status,a?.value,a?.reason,
                    before.correct,b?.status,b?.value,b?.reason,after.correct,change)
            })
        summarizeMetrics(dir.resolve("METRICS.tsv"), listOf(left,right).associateBy { it.arm.id })
        if (panel == "G0") writeGraph(dir, listOf(left,right).associateBy { it.arm.id })
        if (panel == "D") {
            writeValidationAudit(left.resolveDir(dir), left)
            writeValidationAudit(right.resolveDir(dir), right)
        }
    }
    writeTsv(out.resolve("PAIRED_BASELINE_SUMMARY.tsv"), listOf("panel","n","baseline_status","revised_status",
        "baseline_correct","revised_correct","gain","regression","changed_outcome_or_reason","delta_ci_lo","delta_ci_hi",
        "baseline_wall_ms","revised_wall_ms"),summary.asSequence())
    val receipt = """{"schema":"oa-fusion-01r-paired-replay-v1","baseline_sha256":${quote(artifactHashes[0])},
        "revised_sha256":${quote(artifactHashes[1])},"historical_freeze_manifest_sha256":${quote(sha256(frozen.resolve("freeze.tsv")))},
        "grader_reads_gold_after_all_predictions":true,"same_account_isolation":"PARTIAL"}"""
    Files.writeString(out.resolve("PAIRED_RECEIPT.json"),receipt+"\n",UTF_8)
}

private fun ArmResult.resolveDir(panelDir: Path) = panelDir.resolve(arm.id)
