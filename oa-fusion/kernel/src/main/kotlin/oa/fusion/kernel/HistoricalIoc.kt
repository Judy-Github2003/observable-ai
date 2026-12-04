// Codex, 2026-12-04. Use the historical IOC registry and scoped goal resolver through a bounded typed entry point.
package oa.fusion.kernel

import ioc.DirectAssembly
import ioc.Events
import ioc.Goal
import ioc.ReleaseStore
import ioc.Resolver
import ioc.Row
import ioc.items
import ioc.row
import ioc.string

data class IocFact(
    val concept: String,
    val entity: String,
    val value: String,
    val unit: String,
    val evidence: String,
    val scope: String = "REQUEST",
    val time: String? = null,
)

data class IocDecision(
    val status: String,
    val value: String = "",
    val unit: String = "",
    val methods: List<String> = emptyList(),
    val evidence: List<String> = emptyList(),
    val reason: String = "",
    val metrics: Map<String, Int> = emptyMap(),
    val sourceRefs: List<String> = emptyList(),
    val mechanisms: Set<String> = emptySet(),
)

object HistoricalIoc {
    private const val historic = "3b883e1c47bfedc1402c465d7a252c3370388f8a:experiments/semantic-ioc-01/kotlin-core/src/main/kotlin/ioc/"
    private val refs = listOf("${historic}Domain.kt", "${historic}Registry.kt#ReleaseStore.read", "${historic}Resolver.kt#Resolver.run")
    private val symbol = Regex("[A-Za-z][A-Za-z0-9_-]{0,63}")
    private val decimal = Regex("[+-]?[0-9]{1,32}(?:\\.[0-9]{1,32})?")

    fun solve(
        concept: String,
        entity: String,
        facts: List<IocFact>,
        shape: String? = null,
        time: String? = null,
        otherEntities: List<String> = emptyList(),
        maxExpansions: Int = 128,
        strategy: String = "R3",
    ): IocDecision {
        if (!symbol.matches(concept) || !symbol.matches(entity) || otherEntities.size > 8 ||
            otherEntities.any { !symbol.matches(it) } || facts.size > 32 || maxExpansions !in 0..256 ||
            strategy !in setOf("R0", "R1", "R2", "R3", "R4") || (shape != null && !symbol.matches(shape)) ||
            (time != null && (time.isBlank() || time.length > 64))
        ) return IocDecision("TYPE_MISMATCH", reason = "invalid_ioc_goal_or_budget")
        if (facts.any { fact ->
                !symbol.matches(fact.concept) || !symbol.matches(fact.entity) || !decimal.matches(fact.value) ||
                    fact.unit.isBlank() || fact.unit.length > 16 || fact.evidence.isBlank() || fact.evidence.length > 128 ||
                    (fact.time != null && (fact.time.isBlank() || fact.time.length > 64))
            } || facts.map { it.evidence }.distinct().size != facts.size
        ) return IocDecision("TYPE_MISMATCH", reason = "invalid_ioc_evidence")

        val goal = Goal(concept, entity, otherEntities)
        val request: Row = mapOf(
            "goal" to (goal.row() + mapOf("time" to time)),
            "facts" to facts.map { fact ->
                mapOf(
                    "concept" to fact.concept, "entity" to fact.entity, "value" to fact.value,
                    "unit" to fact.unit, "scope" to fact.scope, "time" to fact.time, "evidence" to fact.evidence,
                )
            },
            "entities" to if (shape == null) emptyMap() else mapOf(entity to mapOf("shape" to shape)),
            "strategy" to strategy, "budget" to maxExpansions, "depth" to 8, "permissions" to listOf("read"),
        )
        val events = Events("oa-ioc")
        val result = ReleaseStore(DirectAssembly()).use { store ->
            store.read { pinned -> Resolver(request, pinned, events).run(goal) }
        }

        // Observed data and executed amount lookups are different. Retain only leaf facts of the winning plan.
        val usedEvidence = if (result.status == "SUCCESS") {
            val produced = mutableSetOf<Row>()
            val leaves = LinkedHashSet<Row>()
            for (step in result.steps) {
                leaves += step["inputs"].items().map { it.row() }.filterNot { it in produced }
                produced += step["result"].row()
            }
            if (result.steps.isEmpty()) result.result?.let(leaves::add)
            val answers = events.rows.filter { it.string("stage") == "evidence" }
                .distinctBy { it["value"].row() }
            answers.filter { it["value"].row() in leaves }.map { it.string("evidence") }
        } else emptyList()

        return IocDecision(
            result.status, result.result?.string("value").orEmpty(), result.result?.string("unit").orEmpty(),
            result.selected, usedEvidence, result.errors.joinToString(" | "),
            result.metrics.mapNotNull { (key, value) -> (value as? Number)?.toInt()?.let { key to it } }.toMap(),
            refs, setOf("IOC-REG"),
        )
    }
}
