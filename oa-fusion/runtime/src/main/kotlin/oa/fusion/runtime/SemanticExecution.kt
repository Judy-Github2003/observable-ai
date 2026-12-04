// Codex, 2026-12-04. Execute typed hypothetical inventory changes through shared exact arithmetic.
package oa.fusion.runtime

import oa.fusion.kernel.FormalKernel
import oa.fusion.language.QuantityIdentity
import oa.fusion.language.QuantityPlan
import java.math.BigInteger

internal fun executeQuantity(plan: QuantityPlan, source: String, disabled: Set<String>, trace: ExecutionTrace): RunResult {
    if ("SL2-STATE" in disabled || "ES-FORMAL" in disabled) return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
    if (plan.initial.groupBy { it.identity }.values.any { entries -> entries.map { it.amount }.distinct().size > 1 }) {
        return RunResult("UNRESOLVED", reason = "CONFLICTING_INITIAL_HOLDING")
    }
    val inventory = plan.initial.associate { it.identity to it.amount }.toMutableMap()
    val sourceRefs = plan.initial.associate { it.identity to source }.toMutableMap()

    fun change(identity: QuantityIdentity, operator: String, quantity: BigInteger): RunResult {
        val prior = inventory.getValue(identity)
        val refs = listOf(source, sourceRefs.getValue(identity)).distinct()
        return trace.within("ES-FORMAL", refs, "HYPOTHETICAL_QUANTITY_TRANSITION") {
            trace.emit("ES-FORMAL", "CONSUMED", refs)
            val value = FormalKernel.math(operator, prior.toString(), quantity.toString(), identity.unit) { mechanism ->
                trace.emit(mechanism, "CONSUMED", refs, reason = "KERNEL_OPERATION")
            }
            val result = artifactId("balance", identity.toString(), value.status, value.value, value.reason)
            trace.emit("ES-FORMAL", if (value.status == "OK") "PRODUCED" else "NO_RESULT", refs, result, value.reason)
            if (value.status == "OK") {
                inventory[identity] = value.value.toBigInteger()
                sourceRefs[identity] = result
            }
            RunResult(value.status, value.value, value.reason, listOf(result))
        }
    }

    for (movement in plan.movements) {
        val amount = inventory[movement.from] ?: return RunResult("UNRESOLVED", reason = "UNKNOWN_SOURCE_HOLDING")
        if (amount < movement.amount || movement.amount.signum() < 0 || movement.from == movement.to ||
            movement.from.item != movement.to.item || movement.from.unit != movement.to.unit
        ) return RunResult("UNRESOLVED", reason = "INCONSISTENT_EVENT_QUANTITIES")

        val debit = change(movement.from, "-", movement.amount)
        if (debit.status != "OK") return debit
        // Receiving a quantity alone does not establish the recipient's prior holdings.
        if (movement.to in inventory) {
            val credit = change(movement.to, "+", movement.amount)
            if (credit.status != "OK") return credit
        }
    }
    val amount = inventory[plan.query] ?: return RunResult("UNRESOLVED", reason = "UNKNOWN_QUERY_HOLDING")
    val result = artifactId("quantity", plan.query.toString(), amount.toString())
    trace.emit("SL2-STATE", "PRODUCED", listOf(source, sourceRefs.getValue(plan.query)).distinct(), result, "HYPOTHETICAL_BALANCE")
    return RunResult("OK", amount.toString(), evidence = listOf(result))
}
