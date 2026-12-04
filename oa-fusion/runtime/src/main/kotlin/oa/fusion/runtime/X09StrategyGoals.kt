// Codex (/root/meta_x09), 2026-12-04. Consume selected DMRV actions and route permitted post-training feedback.
package oa.fusion.runtime

import logic.e3.dmrv.DmrvExample
import oa.fusion.kernel.X09StrategySession
import java.sql.SQLException

private const val x09Version = "oa-meta-x09-v1"
private val feedbackGoal = Regex("strategy feedback ([A-Za-z0-9][A-Za-z0-9._:-]{0,95}) (-?(?:0|1)(?:\\.[0-9]{1,12})?)")

internal fun x09BitGoal(
    session: X09StrategySession,
    runId: String,
    probe: Int,
    observations: List<DmrvExample>,
    disabled: Set<String>,
    input: String,
    trace: ExecutionTrace,
): RunResult {
    val selected = try {
        session.synthesize(runId, probe, observations, disabled)
    } catch (invalid: IllegalArgumentException) {
        return RunResult("REJECTED", reason = invalid.x09Reason("X09_INPUT_OR_BUDGET"))
    } catch (_: SQLException) {
        return RunResult("UNRESOLVED", reason = "X09_STATE_IO")
    }
    val reply = selected.answer
    val action = selected.action.name
    val mode = selected.mode.name
    val version = selected.version.toString()
    val context = selected.context
    val candidates = reply.evidence["candidate_count"].orEmpty()
    val legal = X09StrategySession.grammarCounts.entries.joinToString(",") { "${it.key.name}:${it.value}" }
    val attributes = "mode=$mode|policy_version=$version|action=$action|context=$context|" +
        "reason=${selected.rationale}|prior_feedback=${selected.priorFeedback}|search_budget=${X09StrategySession.searchBudget}|snapshot_sha256=${selected.snapshotSha}|" +
        "legal_actions=$legal|public_task_sha256=${selected.taskHash}"
    return trace.within("DMRV-SELECT", listOf(input), "ORDINARY_X09") {
        val snapshot = "x09-snapshot:" + selected.snapshotSha
        val dependencies = if (selected.usedSnapshot) {
            // The version is a real input only for empirical selection. Fixed/random arms do not consume it.
            trace.emit("X09-POLICY", "PRODUCED", listOf(input), snapshot,
                "version=$version|feedback=${selected.priorFeedback}", version = x09Version)
            trace.emit("DMRV-SELECT", "CONSUMED", listOf(snapshot), reason = "VERSIONED_EMPIRICAL_POLICY", version = x09Version)
            listOf(input, snapshot)
        } else listOf(input)
        val actionRef = artifactId("x09-action", selected.taskHash, version, mode, action)
        trace.emit("DMRV-SELECT", "PRODUCED", dependencies, actionRef, attributes, version = x09Version)
        trace.emit("DMRV-SEARCH", "CONSUMED", listOf(actionRef),
            reason = "search_space=$action|candidates=$candidates|remaining=${reply.evidence["remaining"].orEmpty()}|" +
                "classes=${reply.evidence["classes"].orEmpty()}|diagnostic_passes=2|feedback_cost=0", version = x09Version)
        val verdict = artifactId("x09-verdict", actionRef, reply.result.status, reply.result.value, reply.result.reason)
        val program = reply.evidence["program"].orEmpty()
        if (reply.result.status == "OK" && program.isNotBlank() && "B0-INTERPRET" in reply.consumed) {
            val plan = artifactId("x09-program", program)
            trace.emit("DMRV-SEARCH", "PRODUCED", listOf(actionRef, input), plan, "program=$program", version = x09Version)
            trace.emit("B0-INTERPRET", "CONSUMED", listOf(plan, input), reason = "DMRV_SELECTED_PROGRAM_EXECUTED", version = x09Version)
            trace.emit("B0-INTERPRET", "PRODUCED", listOf(plan), verdict, "status=OK", version = x09Version)
        } else {
            trace.emit("DMRV-SEARCH", "NO_RESULT", dependencies + actionRef, verdict,
                "status=${reply.result.status}|program=$program", version = x09Version)
        }
        RunResult(reply.result.status, reply.result.value, reply.result.reason, listOf(verdict))
    }
}

internal fun x09Feedback(
    session: X09StrategySession,
    text: String,
    input: String,
    trace: ExecutionTrace,
): RunResult {
    val match = feedbackGoal.matchEntire(text) ?: return RunResult("REJECTED", reason = "X09_FEEDBACK_SYNTAX")
    val id = match.groupValues[1]
    val reward = match.groupValues[2].toDoubleOrNull() ?: return RunResult("REJECTED", reason = "X09_FEEDBACK_REWARD")
    return trace.within("X09-FEEDBACK", listOf(input), "PREAUTHORIZED_PAST_TRAINING_REQUEST") {
        try {
            val receipt = session.feedback(id, reward)
            val outcome = if (receipt.duplicate) "IDENTICAL_DUPLICATE" else "COMMITTED"
            val ref = artifactId("x09-feedback", id, receipt.version.toString(), outcome)
            trace.emit("X09-FEEDBACK", "PRODUCED", listOf(input), ref,
                "training_id=$id|policy_version=${receipt.version}|status=$outcome|feedback_cost=${if (receipt.duplicate) 0 else 1}",
                version = x09Version)
            RunResult("OK", receipt.version.toString(), outcome, listOf(ref))
        } catch (invalid: IllegalArgumentException) {
            val reason = invalid.x09Reason("X09_FEEDBACK_INVALID")
            trace.emit("X09-FEEDBACK", "NO_RESULT", listOf(input), reason = reason, version = x09Version)
            RunResult("REJECTED", reason = reason)
        } catch (_: SQLException) {
            trace.emit("X09-FEEDBACK", "NO_RESULT", listOf(input), reason = "X09_STATE_IO", version = x09Version)
            RunResult("UNRESOLVED", reason = "X09_STATE_IO")
        }
    }
}

private fun IllegalArgumentException.x09Reason(fallback: String): String =
    message?.takeIf { it.matches(Regex("X09_[A-Z0-9_]+")) } ?: fallback
