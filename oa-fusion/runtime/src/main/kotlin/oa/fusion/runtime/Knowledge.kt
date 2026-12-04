// Codex, 2026-12-04. Read frozen stores under explicit source permissions.
package oa.fusion.runtime

import oa.fusion.language.LexicalEntry
import oa.fusion.language.LexicalPort
import java.nio.file.Files
import java.nio.file.Path
import java.sql.Connection
import java.sql.DriverManager

class FrozenKnowledge(lexicalPath: Path?, semanticPath: Path?) : AutoCloseable {
    private val lexical = lexicalPath?.let(::openReadOnly)
    private val semantic: Connection?

    init {
        try {
            semantic = semanticPath?.let(::openReadOnly)
        } catch (failure: Throwable) {
            lexical?.close()
            throw failure
        }
    }

    private var lexicalQueries = 0
    private var lexicalMisses = 0
    private var semanticQueries = 0
    private var semanticMisses = 0

    val hasLexical: Boolean get() = lexical != null
    val hasSemantic: Boolean get() = semantic != null
    val lexicalPort = LexicalPort(::lookupLexical)

    private fun lookupLexical(form: String): List<LexicalEntry> {
        val db = lexical ?: return emptyList()
        if (form.isBlank() || form.codePointCount(0, form.length) > 16) return emptyList()
        lexicalQueries++
        val result = db.prepareStatement(
            """
            SELECT l.form, l.upos, l.source, s.sha256, l.sense_id, l.frequency
            FROM lexical l JOIN source s ON l.source = s.id
            WHERE l.form = ?
              AND ((s.id = 'CC-CEDICT' AND s.rights = 'CC BY-SA 4.0')
                OR (s.id = 'HSK-3.0' AND s.rights = 'CC BY 4.0')
                OR (s.id = 'KAIKKI-ZH' AND s.rights = 'CC BY-SA 4.0, upstream Wiktionary lineage')
                OR (s.id = 'UD-GSDSIMP-TRAIN' AND s.rights LIKE 'UD annotations CC BY-SA 4.0.%'))
            ORDER BY l.priority, l.source, l.ref LIMIT 16
            """.trimIndent()
        ).use { query ->
            query.setString(1, form)
            query.executeQuery().use { rows ->
                buildList {
                    while (rows.next()) {
                        add(LexicalEntry(rows.getString(1), rows.getString(2), rows.getString(3), rows.getString(4), rows.getString(5), rows.getLong(6)))
                    }
                }.distinct()
            }
        }
        if (result.isEmpty()) lexicalMisses++
        return result
    }

    // AS-SRL local research grant covers this bounded provenance lookup; source text stays in the DB.
    fun predicateReferences(predicate: String): List<String> {
        val db = semantic ?: return emptyList()
        semanticQueries++
        val evidence = db.prepareStatement(
            """
            SELECT id, signature FROM knowledge
            WHERE query = ? AND kind = 'PREDICATE_OCCURRENCE' AND source = 'AS-SRL'
            ORDER BY id LIMIT 8
            """.trimIndent()
        ).use { query ->
            query.setString(1, predicate)
            query.executeQuery().use { rows ->
                buildList { while (rows.next()) add(artifactId("as-srl", rows.getString(1), rows.getString(2))) }
            }
        }
        if (evidence.isEmpty()) semanticMisses++
        return evidence
    }

    fun counters(): KnowledgeCounters = KnowledgeCounters(lexicalQueries, lexicalMisses, semanticQueries, semanticMisses)

    override fun close() {
        try {
            lexical?.close()
        } finally {
            semantic?.close()
        }
    }

    private fun openReadOnly(path: Path): Connection {
        val real = path.toRealPath()
        require(Files.isRegularFile(real)) { "knowledge asset is not a regular file" }
        return DriverManager.getConnection("jdbc:sqlite:" + real.toUri().toASCIIString() + "?mode=ro&immutable=1").also { db ->
            try {
                db.createStatement().use { it.execute("PRAGMA query_only=ON") }
            } catch (failure: Exception) {
                db.close()
                throw failure
            }
        }
    }
}

data class KnowledgeCounters(val lexicalQueries: Int, val lexicalMisses: Int, val semanticQueries: Int, val semanticMisses: Int)