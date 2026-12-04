// Gemini 4 Neon, 2026-12-04. Encapsulated internal observation metrics store for oa.fusion.observation.
package oa.fusion.observation.internal

import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

internal data class MechanismCounters(
    val invocations: AtomicLong = AtomicLong(),
    val errors: AtomicLong = AtomicLong(),
    val totalNanos: AtomicLong = AtomicLong(),
    val maxNanos: AtomicLong = AtomicLong(),
)

internal class ObservationMetricsStore {
    private val byMechanism = ConcurrentHashMap<String, MechanismCounters>()
    private val totalInvocations = AtomicLong()
    private val totalErrors = AtomicLong()

    fun record(mechanism: String, isError: Boolean, elapsedNanos: Long) {
        totalInvocations.incrementAndGet()
        if (isError) totalErrors.incrementAndGet()
        val counters = byMechanism.computeIfAbsent(mechanism) { MechanismCounters() }
        counters.invocations.incrementAndGet()
        if (isError) counters.errors.incrementAndGet()
        counters.totalNanos.addAndGet(elapsedNanos)
        counters.maxNanos.accumulateAndGet(elapsedNanos, Math::max)
    }

    fun summaryLines(): List<String> = buildList {
        add("metrics_total\tinvocations=${totalInvocations.get()}\terrors=${totalErrors.get()}")
        for ((mech, c) in byMechanism.toSortedMap()) {
            add("metrics_mech\t$mech\tinvocations=${c.invocations.get()}\terrors=${c.errors.get()}\ttotal_ns=${c.totalNanos.get()}\tmax_ns=${c.maxNanos.get()}")
        }
    }
}
