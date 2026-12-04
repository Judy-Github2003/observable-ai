// Gemini 4 Neon, 2026-12-04. Pure Kotlin post-commit lifecycle event and observation contracts (OA-FUSION-02 P2.2).
// Published strictly AFTER SQLite atomic commit succeeds; never emitted on rollback or rejection.
package oa.fusion.contract

enum class CapabilityLifecycleKind {
    ACTIVATED,
    REVOKED,
    RESTORED,
}

/**
 * Immutable record of a committed capability state transition in B0/SQLite.
 * Carries the committed SQLite event sequence and content hash so consumers can enforce
 * idempotency (duplicate suppression) and monotonic version fencing.
 */
data class CapabilityLifecycleEvent(
    val eventId: String,
    val sqliteSequence: Long,
    val kind: CapabilityLifecycleKind,
    val capabilityId: String,
    val version: Int,
    val contentHash: String,
    val reason: String,
    val committedAt: String,
    val parentPins: List<CapabilityPinRef> = emptyList(),
    val stateRevision: Long = sqliteSequence,
)

/** Host-supplied post-commit publisher (wired to Spring ApplicationEventPublisher in spring-app, or direct list in CLI). */
fun interface CapabilityLifecyclePublisher {
    fun publish(event: CapabilityLifecycleEvent)

    companion object {
        val NOOP: CapabilityLifecyclePublisher = CapabilityLifecyclePublisher { }
    }
}

/** Real consumer of committed lifecycle events (e.g. discovery cache invalidator or FDA lifecycle audit). */
fun interface CapabilityLifecycleConsumer {
    fun onLifecycleEvent(event: CapabilityLifecycleEvent)
}

/** Non-intrusive observation hook (metrics/latency/error counts) separated from FDA occurrence IDs. */
interface InvocationObserver {
    fun onInvocationComplete(goal: CapabilityGoal, invocation: CapabilityInvocation)

    companion object {
        val NOOP: InvocationObserver = object : InvocationObserver {
            override fun onInvocationComplete(goal: CapabilityGoal, invocation: CapabilityInvocation) = Unit
        }
    }
}

/** Snapshot of lifecycle consumer handling receipts for verifiable audit (emission != consumption). */
data class LifecycleConsumerReceipt(
    val consumerName: String,
    val receivedCount: Long,
    val processedCount: Long,
    val duplicateIgnoredCount: Long,
    val lastEventId: String,
    val lastSequence: Long,
    val invalidationsPerformed: Long = 0L,
)
