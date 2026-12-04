// Codex, 2026-12-04. Compose scoped quantities as typed state references for shared formal execution.
package oa.fusion.language

internal data class QuantityProjection(
    val plan: QuantityPlan?, val legacy: QuantityGoal?, val reason: String, val bindings: List<String> = emptyList(),
)

internal object QuantityPlanning {
    fun project(
        events: List<LanguageEvent>, clauseCount: Int, eventRefs: List<String>, trace: LanguageTrace,
    ): QuantityProjection {
        val bindings = mutableListOf<String>()
        fun failure(reason: String): QuantityProjection {
            trace.inspect("L2G-PLAN","REJECTED",eventRefs+bindings,reason)
            return QuantityProjection(null,null,reason,bindings)
        }
        if (events.size < 3 || events.size != clauseCount) return failure("INCOMPLETE_OR_AMBIGUOUS_EVENT_CHAIN")
        if (events.last().kind != StructureKind.QUANTITY_QUERY ||
            events.dropLast(1).any { it.kind == StructureKind.QUANTITY_QUERY || it.kind == StructureKind.SURFACE }) {
            return failure("UNSUPPORTED_EVENT_ORDER")
        }
        val statements = events.dropLast(1)
        if (statements.any { it.scope != Scope.ASSERTED }) return failure("NON_ASSERTED_EVENT")
        val query = identity(events.last()) ?: return failure("UNKNOWN_QUERY_IDENTITY")
        val holdings = linkedMapOf<QuantityIdentity, QuantityHolding>()
        val movements = mutableListOf<QuantityMovement>()
        val previouslyTouched = mutableSetOf<QuantityIdentity>()
        val stockProofs = linkedMapOf<QuantityIdentity,String>()
        for ((index,event) in statements.withIndex()) {
            val eventRef = eventRefs[index]
            val source = identity(event) ?: return failure("INCOMPATIBLE_EVENT_IDENTITIES")
            val count = event.amount ?: return failure("UNKNOWN_EVENT_QUANTITY")
            when (event.kind) {
                StructureKind.POSSESSION -> {
                    // Duplicate and post-transfer stock observations need a temporal reconciliation contract.
                    if (source in holdings || source in previouslyTouched) return failure("AMBIGUOUS_HOLDING_TIME")
                    val holding = QuantityHolding(source,count)
                    holdings[source] = holding
                    stockProofs[source] = trace.produce("L2G-PLAN",listOf(eventRef),digest("initial-stock-binding",holding),
                        "INITIAL_STOCK_BINDING").also(bindings::add)
                }
                StructureKind.TRANSFER -> {
                    val destination = event.recipient?.let { source.copy(owner=it) }
                        ?: return failure("INCOMPATIBLE_EVENT_IDENTITIES")
                    if (destination == source) return failure("INCOMPATIBLE_EVENT_IDENTITIES")
                    if (source !in holdings) return failure("UNKNOWN_DEBIT_STOCK")
                    previouslyTouched.add(source)
                    previouslyTouched.add(destination)
                    val movement = QuantityMovement(source,destination,count)
                    movements.add(movement)
                    val stock = trace.produce("L2G-PLAN",listOf(eventRef,stockProofs.getValue(source))+
                        listOfNotNull(stockProofs[destination]),digest("movement-binding",index,movement),
                        "ORDERED_MOVEMENT_BINDING").also(bindings::add)
                    stockProofs[source] = stock
                    if (destination in holdings) stockProofs[destination] = stock
                }
                StructureKind.QUANTITY_QUERY, StructureKind.SURFACE -> return failure("UNSUPPORTED_EVENT_ORDER")
            }
        }
        if (query !in holdings) {
            if (holdings.keys.any { it.owner == query.owner }) return failure("INCOMPATIBLE_ITEM_OR_UNIT")
            return failure("UNKNOWN_QUERY_STOCK")
        }
        if (movements.isEmpty() || movements.none { query == it.from || query == it.to }) {
            return failure("NO_MOVEMENT_FOR_QUERY")
        }
        bindings.add(trace.produce("L2G-PLAN",listOf(eventRefs.last(),stockProofs.getValue(query)),
            digest("query-stock-binding",query),"FINAL_STOCK_QUERY_BINDING"))
        val plan = QuantityPlan(holdings.values.toList(),movements,query)
        val onlyMovement = movements.singleOrNull()
        val onlyHolding = holdings.values.singleOrNull()
        if (onlyMovement != null && onlyHolding != null && onlyMovement.from == query && onlyHolding.identity == query) {
            if (onlyMovement.amount > onlyHolding.amount) return failure("INCONSISTENT_EVENT_QUANTITIES")
            return QuantityProjection(plan,QuantityGoal(query.owner,query.item,query.unit,onlyHolding.amount,onlyMovement.amount),
                "EXACT_GOAL_PROJECTED",bindings)
        }
        return QuantityProjection(plan,null,"EXACT_MOVEMENT_PLAN_PROJECTED",bindings)
    }

    private fun identity(event: LanguageEvent): QuantityIdentity? {
        val owner = event.actor ?: return null
        val item = event.item ?: return null
        val unit = event.unit ?: return null
        return QuantityIdentity(owner,item,unit)
    }
}
