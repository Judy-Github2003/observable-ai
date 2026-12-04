// Codex, 2026-12-04. Port the PR01 bounded numerical hypothesis grammar and query ordering to Kotlin/JVM.
package oa.fusion.kernel

enum class ProgramFamily { LINEAR, CLAMP, HINGE, RESIDUE, QUADRATIC }

/** Fixed historical grammar. The host supplies observations; a program contains only student-selected parameters. */
data class InferredProgram(val family: ProgramFamily, val a: Int, val b: Int) {
    init { require(a in 2..6 && b in -2..3) }

    fun predict(x: Long): Long {
        require(x in -HistoricalProgramLearning.maxInput..HistoricalProgramLearning.maxInput)
        val coefficient = a.toLong()
        return when (family) {
            ProgramFamily.LINEAR -> coefficient * x + b
            ProgramFamily.CLAMP -> minOf(x, coefficient) + b
            ProgramFamily.HINGE -> maxOf(0L, x - coefficient) + b
            // Python's positive-divisor modulo has a nonnegative remainder for negative observations.
            ProgramFamily.RESIDUE -> Math.floorMod(x, coefficient) + b
            ProgramFamily.QUADRATIC -> coefficient * x * x + b
        }
    }
}

data class ProgramInduction(
    val status: String,
    val program: InferredProgram? = null,
    val candidateCount: Int = 0,
    val nextQuery: Long? = null,
    val reason: String = "",
    val mechanisms: Set<String> = emptySet(),
    val sourceRefs: List<String> = emptyList(),
)

data class ProgramVerification(
    val status: String,
    val checked: Int,
    val failedInputs: List<Long>,
    val reason: String = "",
)

object HistoricalProgramLearning {
    const val maxInput: Long = 1_000_000_000L
    const val source = "LOCAL_UNTRACKED:experiments/program-research-01/study_discovery.py#sha256=bfed0c161225d36ffb4c1796b3fca0555dab1b6b1dfa1a77f4b566e7ef8fa0a4"
    private val space = ProgramFamily.entries.flatMap { family ->
        (2..6).flatMap { coefficient -> (-2..3).map { constant -> InferredProgram(family, coefficient, constant) } }
    }

    fun induce(
        observations: Map<Long, Long>,
        queryPool: List<Long> = (0L..9L).toList(),
        maxQueries: Int = 4,
    ): ProgramInduction {
        if (maxQueries !in 1..4 || queryPool.size !in 1..64 || queryPool.toSet().size != queryPool.size ||
            queryPool.any { it !in -maxInput..maxInput } || !queryPool.containsAll(observations.keys)
        ) {
            return ProgramInduction("REJECTED", reason = "invalid_numeric_induction_domain")
        }
        if (observations.size > maxQueries) return ProgramInduction("RESOURCE_LIMIT", reason = "query_budget")
        val survivors = space.filter { program -> observations.all { (x, output) -> program.predict(x) == output } }
        val remaining = queryPool.filterNot(observations::containsKey)
        val next = if (survivors.size > 1 && observations.size < maxQueries) {
            remaining.minWithOrNull(
                compareBy<Long> { point -> rankQuery(point, survivors).first }
                    .thenBy { point -> rankQuery(point, survivors).second }
                    .thenBy { it },
            )
        } else null
        val status = when (survivors.size) {
            0 -> "OUTSIDE_CANDIDATE_SPACE"
            1 -> "IDENTIFIED"
            else -> "UNRESOLVED"
        }
        return ProgramInduction(
            status, survivors.singleOrNull(), survivors.size, next,
            if (status == "UNRESOLVED" && next == null) "no_affordable_observation" else "",
            setOf("PG-LEARN"), listOf(source),
        )
    }

    /**
     * Holdout targets stay outside proposal fitting. Evaluate every supplied case before returning the receipt.
     */
    fun verify(
        program: InferredProgram,
        training: Map<Long, Long>,
        heldout: Map<Long, Long>,
    ): ProgramVerification {
        if (training.isEmpty() || heldout.size !in 4..64 || heldout.keys.any { it in training || it !in -maxInput..maxInput } ||
            training.keys.any { it !in -maxInput..maxInput }
        ) {
            return ProgramVerification("REJECTED", 0, emptyList(), "invalid_or_overlapping_holdout")
        }
        if (training.any { (x, target) -> program.predict(x) != target }) {
            return ProgramVerification("REJECTED", 0, emptyList(), "program_does_not_fit_training")
        }
        val failed = heldout.toSortedMap().filter { (x, target) -> program.predict(x) != target }.keys.toList()
        return ProgramVerification(if (failed.isEmpty()) "VERIFIED" else "COUNTEREXAMPLE", heldout.size, failed)
    }

    /**
     * A smaller squared partition leaves fewer surviving alternatives after the reply.
     * The secondary sort chooses more singleton partitions, following historical rank_query.
     */
    private fun rankQuery(point: Long, programs: List<InferredProgram>): Pair<Int, Int> {
        val partitions = programs.groupingBy { it.predict(point) }.eachCount().values
        return partitions.sumOf { it * it } to -partitions.count { it == 1 }
    }
}
