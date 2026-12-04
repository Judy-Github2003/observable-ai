// Codex, 2026-12-04. Bounded student-learning replay through three unified runtime entrances.
package oa.fusion.runtime

import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.LearningExample
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path

internal fun learningDemo(directory: Path): Int {
    require(!Files.exists(directory)) { "learning demonstration requires a new evidence directory" }
    Files.createDirectories(directory)
    val db = directory.resolve("capability-state.sqlite")
    val rows = mutableListOf<List<String>>()
    val events = mutableListOf<TraceEvent>()
    val name = "shape-policy"
    val schema = mapOf("verified" to listOf("yes", "no"), "kind" to listOf("range", "point"),
        "view" to listOf("training", "retained"))
    fun examples(view: String): List<LearningExample> = schema.getValue("verified").flatMap { verified ->
        schema.getValue("kind").map { kind ->
            val features = mapOf("verified" to verified, "kind" to kind, "view" to view)
            LearningExample(listOf(view, verified, kind).joinToString("-"), features, verified == "yes" && kind == "range")
        }
    }
    val holdout = examples("retained")
    val positive = holdout.single { it.expected }.fields
    LearnedKernel(db).use { learner ->
        val runtime = UnifiedRuntime(learner = learner)
        val proposed = learner.propose(name, 1, schema, examples("training"))
        rows.add(listOf("propose", proposed.status, "1", proposed.contentHash, proposed.rule,
            "generated=" + proposed.generated + ",surviving=" + proposed.surviving + ",source=" + proposed.source))
        check(proposed.status == "PROPOSED") { "bounded learner did not produce a proposal" }
        val activated = learner.verifyAndActivate(name, 1, holdout)
        rows.add(listOf("verify_activate", activated.status, "1", activated.contentHash, "",
            "passed=" + activated.verified + "/" + activated.verificationCount))
        check(activated.status == "ACTIVE") { "independent holdout did not admit the proposal" }
        fun runAll(stage: String, version: Int, hash: String, expectedActive: Boolean) {
            for (domain in listOf(Domain.MATH, Domain.LOGIC, Domain.CODE)) {
                val id = stage + "-" + domain.name.lowercase()
                val result = runtime.callLearned(id, domain, name, version, hash, positive, events::add)
                rows.add(listOf(id, result.status, version.toString(), hash, result.value, result.reason))
                if (expectedActive) {
                    check(result.status == "OK")
                    check(result.value == if (domain == Domain.MATH) "1" else "true")
                } else check(result.status == "REJECTED")
            }
        }
        runAll("active", 1, activated.contentHash, true)
        val revoked = learner.revoke(name, 1, "development-revocation", proposed.evidenceHash)
        rows.add(listOf("revoke", revoked.status, "1", revoked.contentHash, "", revoked.reason))
        check(revoked.status == "REVOKED")
        runAll("revoked", 1, activated.contentHash, false)
        val recovered = learner.restore(name, 1, 2, holdout)
        rows.add(listOf("restore", recovered.status, "2", recovered.contentHash, "",
            "passed=" + recovered.verified + "/" + recovered.verificationCount))
        check(recovered.status == "ACTIVE")
        runAll("restored", 2, recovered.contentHash, true)
        for (event in learner.outbox()) {
            rows.add(listOf("outbox-" + event.sequence, event.kind, event.version.toString(), "", "", event.capabilityId))
        }
    }
    Files.newBufferedWriter(directory.resolve("LEARNING_RECEIPTS.tsv"), UTF_8).use { output ->
        output.appendLine("step\tstatus\tversion\tcontent_hash\tvalue\tdetail")
        for (row in rows) output.appendLine(row.joinToString("\t"))
    }
    Files.newBufferedWriter(directory.resolve("LEARNING_TRACE.tsv"), UTF_8).use { output ->
        output.appendLine("run_id\tseq\tmechanism\tversion\tevent\tinputs\toutput\treason")
        for (event in events) {
            output.appendLine(listOf(event.runId, event.sequence, event.mechanism, event.version, event.event,
                event.inputs.joinToString(","), event.output, event.reason).joinToString("\t"))
        }
    }
    println("development learning replay: " + rows.size + " lifecycle and outbox rows")
    return 0
}