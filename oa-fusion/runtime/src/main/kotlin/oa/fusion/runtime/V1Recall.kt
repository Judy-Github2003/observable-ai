// Codex, 2026-12-04. Preserve historical V1 exact lookup in an immutable, provenance-only adapter.
package oa.fusion.runtime

import java.nio.ByteBuffer
import java.nio.file.Files
import java.nio.file.Path
import java.security.MessageDigest
import java.sql.Connection
import java.sql.DriverManager
import java.util.HexFormat

internal data class V1RecallHit(val provenanceSha256: String)

/** Query a pinned, quiescent copy of the historical V1 store without creating or updating it. */
internal class V1Recall(path: Path) {
    private val database = path.toRealPath().also { require(Files.isRegularFile(it) && Files.isReadable(it)) }

    init {
        open().use { db ->
            val version = db.createStatement().use { statement ->
                statement.executeQuery("PRAGMA user_version").use { row -> if (row.next()) row.getInt(1) else -1 }
            }
            require(version == 1) { "Unsupported V1 recall database schema" }
            db.createStatement().use { statement ->
                statement.executeQuery("SELECT $columns, question_key, normalizer_version, verification_status FROM answers LIMIT 0").close()
            }
        }
    }

    fun find(question: String): V1RecallHit? = open().use { db ->
        // The frozen V1 key is the original question, with no trim, Unicode normalization or case folding.
        db.prepareStatement("""
            SELECT $columns FROM answers
            WHERE question_key COLLATE BINARY = ?
            AND normalizer_version = 'identity-v1' AND verification_status = 'unverified'
        """.trimIndent()).use { query ->
            query.setString(1,question)
            query.executeQuery().use { row ->
                if (!row.next()) null else V1RecallHit(
                    provenance((1..columnCount).map(row::getString)),
                )
            }
        }
    }

    private fun open(): Connection {
        // SQLite immutable mode avoids state-file creation. A live journal cannot be treated as a frozen snapshot.
        require(listOf("-wal","-shm","-journal").none {
            Files.exists(database.resolveSibling(database.fileName.toString()+it))
        }) { "V1 recall requires a quiescent database with no live sidecars" }
        return DriverManager.getConnection("jdbc:sqlite:" + database.toUri().toASCIIString() + "?mode=ro&immutable=1")
    }

    companion object {
        private const val columns = """raw_question, response, source_runtime, source_provider,
                              configured_model, teacher_session_id, source_run_id, created_at"""
        private const val columnCount = 8
    }
}

private fun provenance(values: List<String?>): String {
    val digest = MessageDigest.getInstance("SHA-256")
    digest.update("oa.v1.recall.provenance.v1".toByteArray(Charsets.UTF_8))
    for (value in values) {
        val bytes = value?.toByteArray(Charsets.UTF_8)
        digest.update(ByteBuffer.allocate(4).putInt(bytes?.size ?: -1).array())
        if (bytes != null) digest.update(bytes)
    }
    return HexFormat.of().formatHex(digest.digest())
}

/** Reproduce the source lookup contract only against a newly created synthetic fixture. */
internal fun runRecallDemo(directory: Path): Int {
    val root = Files.createTempDirectory(Files.createDirectories(directory),"v1-recall-")
    val database = root.resolve("fixture.sqlite")
    val original = "查验记录 A？"
    val revoked = "查验已撤销记录？"
    val otherNormalizer = "查验其他版本？"
    DriverManager.getConnection("jdbc:sqlite:" + database.toAbsolutePath()).use { db ->
        db.autoCommit = false
        db.createStatement().use { statement ->
            statement.executeUpdate("""
                CREATE TABLE answers (
                    question_key TEXT PRIMARY KEY COLLATE BINARY,
                    raw_question TEXT NOT NULL,
                    response TEXT NOT NULL,
                    source_runtime TEXT NOT NULL,
                    source_provider TEXT,
                    configured_model TEXT,
                    teacher_session_id TEXT,
                    source_run_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    normalizer_version TEXT NOT NULL DEFAULT 'identity-v1',
                    kind TEXT NOT NULL DEFAULT 'raw_teacher_answer',
                    verification_status TEXT NOT NULL DEFAULT 'unverified'
                        CHECK (verification_status IN ('unverified','revoked'))
                )
            """.trimIndent())
            statement.execute("PRAGMA user_version=1")
        }
        db.prepareStatement("""
            INSERT INTO answers (question_key,raw_question,response,source_runtime,source_run_id,created_at,
                                normalizer_version,verification_status)
            VALUES (?,?,?,?,?,?,?,?)
        """.trimIndent()).use { insert ->
            val fixture = listOf(
                Triple(original,"identity-v1","unverified"),
                Triple(revoked,"identity-v1","revoked"),
                Triple(otherNormalizer,"foreign-v2","unverified"),
            )
            for ((question,version,status) in fixture) {
                listOf(question,question,"synthetic unverified response","fixture","fixture-1",
                    "2026-12-04T00:00:00Z",version,status).forEachIndexed { index,value ->
                    insert.setString(index+1,value)
                }
                insert.executeUpdate()
            }
        }
        db.commit()
    }
    val before = fileDigest(database)
    val recall = V1Recall(database)
    val proof = recall.find(original)
    val tests = linkedMapOf(
        "exact_hit" to (proof != null && proof == recall.find(original)),
        "paraphrase_miss" to (recall.find("请核对记录 A？") == null),
        "space_miss" to (recall.find("$original ") == null),
        "case_miss" to (recall.find(original.replace(" A"," a")) == null),
        "revoked_miss" to (recall.find(revoked) == null),
        "other_normalizer_miss" to (recall.find(otherNormalizer) == null),
        "database_unchanged" to (before == fileDigest(database) && Files.list(root).use { it.count() } == 1L),
    )
    println("probe\tresult\tevidence")
    for ((case,pass) in tests) {
        val evidence = when (case) {
            "exact_hit" -> proof?.provenanceSha256.orEmpty()
            "database_unchanged" -> before
            else -> ""
        }
        val status = if (pass) "PASS" else "FAIL"
        println("$case\t$status\t$evidence")
    }
    return if (tests.values.all { it }) 0 else 1
}

private fun fileDigest(path: Path): String = HexFormat.of().formatHex(
    MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(path)),
)

