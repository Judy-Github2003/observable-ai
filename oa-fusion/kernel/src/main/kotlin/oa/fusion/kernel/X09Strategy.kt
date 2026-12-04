// Codex (/root/meta_x09), 2026-12-04. Add research-scoped persistent DMRV strategy selection and prior feedback.
package oa.fusion.kernel

import logic.e3.dmrv.DmrvAction
import logic.e3.dmrv.DmrvExample
import logic.e3.dmrv.DmrvFeedback
import logic.e3.dmrv.DmrvGrammar
import logic.e3.dmrv.DmrvMetaPolicy
import logic.e3.dmrv.DmrvPublicTask
import logic.e3.dmrv.DmrvReferenceStudent
import java.nio.file.Files
import java.nio.file.Path
import java.security.MessageDigest
import java.sql.Connection
import java.sql.DriverManager
import java.util.SplittableRandom

enum class X09Mode { FIXED, RANDOM, GLOBAL, CONTEXT }

data class X09Status(val version: Long, val enabled: Boolean, val activeFeedback: Int, val feedbackSpent: Int)
data class X09FeedbackReceipt(val version: Long, val duplicate: Boolean)
data class X09SynthesisReceipt(
    val answer: ResearchResult,
    val action: DmrvAction,
    val mode: X09Mode,
    val version: Long,
    val context: String,
    val rationale: String,
    val usedSnapshot: Boolean,
    val snapshotSha: String,
    val priorFeedback: Int,
    val taskHash: String,
)

/** The same DMRV grammar and formal execution apply to every arm. Learning changes only the chosen grammar action. */
class X09StrategySession(
    path: Path,
    private val mode: X09Mode,
    private val fixedAction: DmrvAction = DmrvAction.ADD_BINARY,
    private val seed: Long = 1L,
    trainingIds: Set<String> = emptySet(),
) {
    private val database = path.toAbsolutePath().normalize()
    private val trainingIds = trainingIds.toSet()

    init {
        require(this.trainingIds.size <= feedbackLimit && this.trainingIds.all(idPattern::matches)) { "X09_TRAINING_IDS" }
    }

    fun synthesize(
        id: String,
        probe: Int,
        observations: List<DmrvExample>,
        disabled: Set<String>,
    ): X09SynthesisReceipt {
        require(probe in 0..15 && observations.size in 1..15 &&
            observations.none { it.input == probe } &&
            observations.distinctBy { it.input }.size == observations.size
        ) { "X09_INPUT_OR_BUDGET" }
        val examples = observations.sortedBy { it.input }
        val publicKey = examples.joinToString(",") { "${it.input}:${it.label}" }
        val taskHash = sha("$probe|$publicKey")
        val context = DmrvReferenceStudent().diagnose(DmrvPublicTask("x09-public", examples)).context()
        val signature = sha("$taskHash|$mode|$fixedAction|$seed")
        if (id !in trainingIds || "B0-IR" in disabled || "B0-INTERPRET" in disabled) {
            return read { db ->
                val head = db?.let(::head) ?: initial
                evaluate(probe, examples, context, taskHash, choose(head, context, taskHash), disabled)
            }
        }

        // A training ID is registered only after this ordinary request actually runs. Replays retain the selected version.
        return write(allowNew = true) { db ->
            val existing = db.prepareStatement(
                "SELECT signature, action, version, rationale, used_snapshot, snapshot_sha, prior_feedback FROM x09_trials WHERE id=?"
            ).use { query ->
                query.setString(1, id)
                query.executeQuery().use { row ->
                    if (!row.next()) null else {
                        require(row.getString(1) == signature) { "X09_TRAINING_ID_REUSED" }
                        Choice(DmrvAction.valueOf(row.getString(2)), row.getLong(3), row.getString(4), row.getBoolean(5), row.getString(6), row.getInt(7))
                    }
                }
            }
            val choice = existing ?: choose(head(db), context, taskHash)
            val result = evaluate(probe, examples, context, taskHash, choice, disabled)
            if (existing == null) db.prepareStatement(
                "INSERT INTO x09_trials(id,signature,task_hash,context,action,version,rationale,used_snapshot,snapshot_sha,prior_feedback) VALUES(?,?,?,?,?,?,?,?,?,?)"
            ).use { insert ->
                insert.setString(1, id)
                insert.setString(2, signature)
                insert.setString(3, taskHash)
                insert.setString(4, context)
                insert.setString(5, choice.action.name)
                insert.setLong(6, choice.version)
                insert.setString(7, choice.rationale)
                insert.setBoolean(8, choice.usedSnapshot)
                insert.setString(9, choice.snapshotSha)
                insert.setInt(10, choice.priorFeedback)
                insert.executeUpdate()
            }
            result
        }
    }

    fun feedback(trainingId: String, reward: Double): X09FeedbackReceipt {
        require(trainingId in trainingIds) { "X09_FEEDBACK_NOT_AUTHORIZED" }
        require(reward.isFinite() && reward in -1.0..1.0) { "X09_FEEDBACK_REWARD" }
        require(Files.isRegularFile(database)) { "X09_FEEDBACK_NO_PRIOR_REQUEST" }
        return write { db ->
            val head = head(db)
            val trial = db.prepareStatement(
                "SELECT context, action FROM x09_trials WHERE id=?"
            ).use { query ->
                query.setString(1, trainingId)
                query.executeQuery().use { row ->
                    require(row.next()) { "X09_FEEDBACK_NO_PRIOR_REQUEST" }
                    DmrvFeedback(row.getString(1), DmrvAction.valueOf(row.getString(2)), reward)
                }
            }
            val duplicate = db.prepareStatement(
                "SELECT reward, active FROM x09_feedback WHERE trial_id=?"
            ).use { query ->
                query.setString(1, trainingId)
                query.executeQuery().use { row ->
                    if (!row.next()) false else {
                        require(row.getBoolean(2) && row.getDouble(1) == reward) { "X09_FEEDBACK_CONFLICT" }
                        true
                    }
                }
            }
            if (duplicate) return@write X09FeedbackReceipt(head.version, duplicate = true)
            require(head.enabled) { "X09_POLICY_REVOKED" }
            require(head.feedbackSpent < feedbackLimit) { "X09_FEEDBACK_BUDGET" }

            // Seal the exact next DMRV snapshot together with the feedback. The task was already decided at its prior version.
            val policy = head.policy()
            policy.observe(trial)
            val next = append(db, head, true, policy.snapshot(), "FEEDBACK")
            db.prepareStatement("INSERT INTO x09_feedback(trial_id,reward,active,version) VALUES(?,?,1,?)").use { insert ->
                insert.setString(1, trainingId)
                insert.setDouble(2, reward)
                insert.setLong(3, next)
                insert.executeUpdate()
            }
            X09FeedbackReceipt(next, duplicate = false)
        }
    }

    fun status(): X09Status = read { db -> (db?.let(::head) ?: initial).status() }
    fun revoke(expectedVersion: Long): X09Status = changeAvailability(expectedVersion, false)
    fun restore(expectedVersion: Long): X09Status = changeAvailability(expectedVersion, true)

    fun retractFeedback(trainingId: String, expectedVersion: Long): X09Status = write { db ->
        val previous = head(db)
        require(previous.version == expectedVersion) { "X09_STALE_VERSION" }
        db.prepareStatement("UPDATE x09_feedback SET active=0,retracted_version=? WHERE trial_id=? AND active=1").use { update ->
            update.setLong(1, previous.version + 1)
            update.setString(2, trainingId)
            require(update.executeUpdate() == 1) { "X09_NO_ACTIVE_FEEDBACK" }
        }
        val policy = DmrvMetaPolicy()
        db.createStatement().use { query ->
            query.executeQuery(
                """SELECT t.context,t.action,f.reward FROM x09_feedback f
                    JOIN x09_trials t ON t.id=f.trial_id WHERE f.active=1 ORDER BY f.version"""
            ).use { rows ->
                while (rows.next()) policy.observe(
                    DmrvFeedback(rows.getString(1), DmrvAction.valueOf(rows.getString(2)), rows.getDouble(3))
                )
            }
        }
        append(db, previous, previous.enabled, policy.snapshot(), "FEEDBACK_RETRACT")
        head(db).status()
    }

    private fun changeAvailability(expectedVersion: Long, enabled: Boolean): X09Status = write { db ->
        val previous = head(db)
        require(previous.version == expectedVersion) { "X09_STALE_VERSION" }
        if (previous.enabled != enabled) {
            append(db, previous, enabled, previous.snapshot, if (enabled) "POLICY_RESTORE" else "POLICY_REVOKE")
        }
        head(db).status()
    }

    private fun evaluate(
        probe: Int,
        examples: List<DmrvExample>,
        context: String,
        taskHash: String,
        choice: Choice,
        disabled: Set<String>,
    ): X09SynthesisReceipt {
        check(grammarCounts.getValue(choice.action) <= searchBudget)
        val answer = HistoricalResearchKernel.evaluate(
            ResearchRequest.Synthesis(probe, examples, ResearchRequest.Strategy.Fixed(choice.action)), disabled
        )
        return X09SynthesisReceipt(answer, choice.action, mode, choice.version, context, choice.rationale,
            choice.usedSnapshot, choice.snapshotSha, choice.priorFeedback, taskHash)
    }

    private fun choose(head: Head, context: String, taskHash: String): Choice {
        val (action, rationale, used) = when (mode) {
            X09Mode.FIXED -> Triple(fixedAction, "FIXED", false)
            X09Mode.RANDOM -> {
                // Use only the public problem fingerprint and prespecified seed, independent of arm/run IDs.
                val hash = taskHash.take(16).toULong(16).toLong()
                val selected = DmrvAction.entries[SplittableRandom(seed xor hash).nextInt(DmrvAction.entries.size)]
                Triple(selected, "RANDOM_UNIFORM", false)
            }
            X09Mode.GLOBAL, X09Mode.CONTEXT -> {
                if (!head.enabled) Triple(fixedAction, "REVOKED_FIXED", false) else {
                    val decision = head.policy().choose(context, mode == X09Mode.CONTEXT)
                    Triple(decision.action, decision.rationale, true)
                }
            }
        }
        val snapshotSha = if (used) sha(head.snapshot.joinToString("\n")) else ""
        return Choice(action, head.version, rationale, used, snapshotSha, if (used) head.activeFeedback else 0)
    }

    private data class Choice(
        val action: DmrvAction, val version: Long, val rationale: String, val usedSnapshot: Boolean, val snapshotSha: String, val priorFeedback: Int,
    )
    private data class Head(
        val version: Long, val enabled: Boolean, val snapshot: List<String>, val activeFeedback: Int, val feedbackSpent: Int,
    ) {
        fun policy(): DmrvMetaPolicy = DmrvMetaPolicy.restore(snapshot)
        fun status() = X09Status(version, enabled, activeFeedback, feedbackSpent)
    }

    private fun head(db: Connection): Head = db.createStatement().use { query ->
        query.executeQuery(
            """SELECT version,enabled,snapshot,(SELECT COUNT(*) FROM x09_feedback WHERE active=1),
                (SELECT COUNT(*) FROM x09_feedback) FROM x09_versions ORDER BY version DESC LIMIT 1"""
        ).use { row ->
            check(row.next()) { "X09_STATE_FORMAT" }
            Head(row.getLong(1), row.getBoolean(2), row.getString(3).lines(), row.getInt(4), row.getInt(5))
        }
    }

    private fun append(db: Connection, prev: Head, enabled: Boolean, snapshot: List<String>, operation: String): Long {
        val next = prev.version + 1
        db.prepareStatement("INSERT INTO x09_versions(version,parent,enabled,snapshot,operation) VALUES(?,?,?,?,?)").use { insert ->
            insert.setLong(1, next)
            insert.setLong(2, prev.version)
            insert.setBoolean(3, enabled)
            insert.setString(4, snapshot.joinToString("\n"))
            insert.setString(5, operation)
            insert.executeUpdate()
        }
        return next
    }

    private fun <T> read(block: (Connection?) -> T): T {
        if (!Files.exists(database)) return block(null)
        // A leave-out/evaluation request can read only, including when it races a separate trainer.
        return DriverManager.getConnection("jdbc:sqlite:${database.toUri().toASCIIString()}?mode=ro").use { db ->
            transaction(db, writable = false) {
                schema(db, allowNew = false)
                block(db)
            }
        }
    }

    private fun <T> write(allowNew: Boolean = false, block: (Connection) -> T): T {
        require(allowNew || Files.isRegularFile(database)) { "X09_STATE_MISSING" }
        require(database.parent?.let { Files.isDirectory(it) } == true) { "X09_STATE_PARENT" }
        return DriverManager.getConnection("jdbc:sqlite:$database").use { db ->
            transaction(db, writable = true) {
                schema(db, allowNew)
                block(db)
            }
        }
    }

    private fun <T> transaction(db: Connection, writable: Boolean, block: () -> T): T {
        db.createStatement().use { statement ->
            statement.execute("PRAGMA busy_timeout=6000")
            statement.execute("PRAGMA foreign_keys=ON")
            statement.execute(if (writable) "BEGIN IMMEDIATE" else "BEGIN")
            try {
                val value = block()
                statement.execute("COMMIT")
                return value
            } catch (failure: Exception) {
                try {
                    statement.execute("ROLLBACK")
                } catch (rollbackFailure: Exception) {
                    failure.addSuppressed(rollbackFailure)
                }
                throw failure
            }
        }
    }

    private fun schema(db: Connection, allowNew: Boolean) {
        val tables = db.createStatement().use { statement ->
            statement.executeQuery("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").use { rows ->
                buildSet { while (rows.next()) add(rows.getString(1)) }
            }
        }
        if (tables == expectedTables) return
        // Never install research tables into an unrelated SQLite database, including the frozen assets.
        require(allowNew && tables.isEmpty()) { "X09_STATE_FORMAT" }
        db.createStatement().use { statement ->
            statement.execute(
                """CREATE TABLE x09_versions (
                    version INTEGER PRIMARY KEY, parent INTEGER REFERENCES x09_versions(version),
                    enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), snapshot TEXT NOT NULL, operation TEXT NOT NULL)"""
            )
            statement.execute(
                """CREATE TABLE x09_trials (
                    id TEXT PRIMARY KEY, signature TEXT NOT NULL, task_hash TEXT NOT NULL, context TEXT NOT NULL,
                    action TEXT NOT NULL, version INTEGER NOT NULL REFERENCES x09_versions(version),
                    rationale TEXT NOT NULL, used_snapshot INTEGER NOT NULL, snapshot_sha TEXT NOT NULL, prior_feedback INTEGER NOT NULL)"""
            )
            statement.execute(
                """CREATE TABLE x09_feedback (
                    trial_id TEXT PRIMARY KEY REFERENCES x09_trials(id), reward REAL NOT NULL,
                    active INTEGER NOT NULL CHECK(active IN (0,1)), version INTEGER NOT NULL REFERENCES x09_versions(version),
                    retracted_version INTEGER)"""
            )
        }
        db.prepareStatement("INSERT INTO x09_versions(version,parent,enabled,snapshot,operation) VALUES(0,NULL,1,?,'INITIAL')").use { insert ->
            insert.setString(1, initial.snapshot.joinToString("\n"))
            insert.executeUpdate()
        }
    }

    companion object {
        const val searchBudget = 44
        private const val feedbackLimit = 256
        private val expectedTables = setOf("x09_versions", "x09_trials", "x09_feedback")
        private val idPattern = Regex("[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
        private val initial = Head(0L, true, DmrvMetaPolicy().snapshot(), 0, 0)
        val grammarCounts: Map<DmrvAction, Int> = DmrvAction.entries.associateWith { DmrvGrammar.options(it).size }

        private fun sha(value: String): String =
            MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
    }
}
