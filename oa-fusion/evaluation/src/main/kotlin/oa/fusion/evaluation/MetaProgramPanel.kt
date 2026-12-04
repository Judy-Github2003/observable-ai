// Codex X11, 2026-12-04. Generate a supported PG panel and preserve the approved pilot's overbudget inputs.
package oa.fusion.evaluation

import java.nio.file.Path

/** Independent arithmetic oracle and bounded PG fixture registry; no runtime or kernel imports. */
object MetaProgramPanel {
    private const val panel = "PGR"
    private const val legacyInputSha256 = "8da4d2392ea4dfca46be60a20db9488a511f6aced3510d107fe5498997ddac29"
    private const val legacyGroup = "legacy-overbudget-control"
    private val legacyId = Regex("PG-[0-9]{2}-(MATH|CODE)")
    private val legacyGoal = Regex("predict (-?[0-9]+) from (.+)")
    private val priorDomains = listOf("MATH", "CODE")
    private val observationPool = listOf(-13L, -8L, -3L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 9L, 11L, 13L, 15L, 19L, 24L)

    private enum class Family { LINEAR, CLAMP, HINGE, RESIDUE, QUADRATIC }

    private data class Formula(val family: Family, val coefficient: Int, val constant: Int) {
        fun value(input: Long): Long {
            val a = coefficient.toLong()
            val offset = when (family) {
                Family.LINEAR -> input * a
                Family.CLAMP -> minOf(input, a)
                Family.HINGE -> maxOf(input - a, 0L)
                Family.RESIDUE -> ((input % a) + a) % a
                Family.QUADRATIC -> input * input * a
            }
            return offset + constant
        }
    }

    private val supportedFormulas = Family.entries.flatMap { family ->
        (2..6).flatMap { a -> (-2..3).map { b -> Formula(family, a, b) } }
    }

    private fun supportedCases(): List<Case> = (0 until 24).flatMap { index ->
        val requested = Formula(Family.entries[index % Family.entries.size], 2 + (index * 2 + index / 5) % 5,
            -2 + (index * 5 + index / 3) % 6)
        require(requested.coefficient in 2..6 && requested.constant in -2..3)
        val probe = (31L + index) * (if (index % 2 == 0) 1 else -1)
        val observations = linkedMapOf<Long, Long>()
        var survivors = supportedFormulas
        // Select no more than four distinct permitted points using the reference formula, before launch.
        while (observations.size < 4 && survivors.size > 1) {
            val point = observationPool.filter { it != probe && it !in observations }.minWith(
                compareBy<Long> { x -> survivors.count { it.value(x) == requested.value(x) } }.thenBy { it },
            )
            observations[point] = requested.value(point)
            survivors = survivors.filter { it.value(point) == observations.getValue(point) }
        }
        require(observations.size in 1..4 && probe !in observations && survivors.singleOrNull() == requested) {
            "PG panel fixture is ambiguous or outside the frozen support domain"
        }
        val inputs = observations.entries.joinToString(",") { (x, y) -> "$x:$y" }
        priorDomains.map { domain ->
            Case("PGR-new-$index-$domain", domain, "predict $probe from $inputs", "supported-positive",
                "program-" + requested.family.name + "-" + index, "EXACT", requested.value(probe).toString())
        }
    }

    private fun legacyCases(legacy: Path): List<Case> {
        require(sha256(legacy) == legacyInputSha256) { "pilot student inputs differ from the approved archive snapshot" }
        return readTsv(legacy, inputHeader).filter { legacyId.matches(it[0]) }.map { (id, domain, request) ->
            require(domain in priorDomains && id.endsWith("-$domain")) { "legacy PG origin mismatch" }
            val match = requireNotNull(legacyGoal.matchEntire(request)) { "legacy PG request format" }
            val inputs = match.groupValues[2].split(',').map { observation ->
                val pieces = observation.split(':')
                require(pieces.size == 2 && pieces[1].toLongOrNull() != null) { "legacy PG observation format" }
                pieces[0].toLong()
            }
            require(inputs.size == 5 && inputs.distinct().size == 5 && match.groupValues[1].toLong() !in inputs) {
                "legacy PG overbudget control precondition"
            }
            // Preserve the exact IDs, domains and requests. The follow-up judge leaves the previous score untouched.
            Case(id, domain, request, legacyGroup, id.substringBeforeLast('-'), "NO_COMMIT", "")
        }.also { rows ->
            require(rows.size == 48 && rows.map(Case::id).distinct().size == 48 &&
                rows.groupingBy(Case::domain).eachCount() == mapOf("MATH" to 24, "CODE" to 24)) {
                "expected the exact 48 paired overbudget pilot inputs"
            }
        }
    }

    private fun prepare(legacy: Path, destination: Path) {
        val historical = legacyCases(legacy)
        val supported = supportedCases()
        require((supported + historical).distinctBy { it.domain to it.request }.size == supported.size + historical.size)
        freezePanels(destination, mapOf(panel to (supported + historical)), """
            # OA-META-LEARNING-01 PG support-domain follow-up

            48 supported ordinary requests across 24 numeric fixtures and two domains. Coefficient 2–6, constant -2–3,
            1–4 distinct observations selected before launch, one unseen query, unique surviving frozen grammar formula.
            48 earlier PR #26 requests are copied as overbudget controls. The prior files and prior scores remain separate.
            In this follow-up the assessor requires no result and the exact frozen entry-point budget reason on those rows.
            Gold remains in the judge directory and the runtime receives only the student TSV.
            PR #26 full student input SHA-256: $legacyInputSha256
        """.trimIndent() + "\n")
    }

    private fun score(frozen: Path, predictions: Path, output: Path) {
        validateFreeze(frozen, listOf(panel))
        val rows = readTsv(frozen.resolve("judge/$panel.gold.tsv"), goldHeader)
        val raw = readTsv(predictions, predictionHeader)
        val outcomes = raw.associateBy { it[0] }
        require(rows.size == 96 && raw.size == outcomes.size && outcomes.keys == rows.map { it[0] }.toSet()) { "PG result set mismatch" }
        val evaluated = rows.map { row ->
            val (id, domain, group, cluster, expected) = row
            val gold = row[5]
            val actual = outcomes.getValue(id)
            require(actual[1] == domain && actual[5].toLongOrNull()?.let { it >= 0 } == true) { "PG result domain or duration mismatch" }
            val pass = when (group) {
                legacyGroup -> expected == "NO_COMMIT" && actual[2] == "UNRESOLVED" && actual[3].isEmpty() && actual[4] == "RESOURCE_LIMIT"
                "supported-positive" -> expected == "EXACT" && actual[2] == "OK" && actual[3] == gold
                else -> error("unexpected PG scoring group")
            }
            listOf(id, domain, group, cluster, expected, gold, actual[2], actual[3], actual[4], actual[5], pass.toString())
        }
        writeTsv(output, listOf("id", "domain", "group", "cluster", "expected", "gold", "status", "value", "reason", "elapsed_ns", "pass"),
            evaluated.asSequence(), frozen = true)
        for ((group, scored) in evaluated.groupBy { it[2] }) {
            println(listOf(group, scored.count { it.last() == "true" }, scored.size).joinToString("\t"))
        }
    }

    @JvmStatic
    fun main(args: Array<String>) {
        when (args.firstOrNull()) {
            "prepare" -> {
                require(args.size == 3) { "prepare <pilot-student.tsv> <new-root>" }
                prepare(Path.of(args[1]), Path.of(args[2]))
            }
            "score" -> {
                require(args.size == 4) { "score <freeze-root> <runtime-predictions.tsv> <new-scores.tsv>" }
                score(Path.of(args[1]), Path.of(args[2]), Path.of(args[3]))
            }
            else -> error("Use prepare or score")
        }
    }
}
