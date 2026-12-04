// Gemini 4 Neon, 2026-12-04. Versioned pure-discovery cache and FDA lifecycle audit consumer (OA-FUSION-02 P2.2/P2.3).
// Key includes capability state revision, authority snapshot, semantic signature, and disabled mechanisms.
// Caches ONLY candidate discovery metadata (never unverified final answers) and invalidates on post-commit events.
package oa.fusion.runtime

import oa.fusion.contract.AcquiredCapability
import oa.fusion.contract.CapabilityLifecycleConsumer
import oa.fusion.contract.CapabilityLifecycleEvent
import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.contract.LifecycleConsumerReceipt
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

data class DiscoveryCacheKey(
    val domain: String,
    val operation: String,
    val purpose: String,
    val signatureDigest: String,
    val stateRevision: Long,
    val authoritySnapshot: String,
    val disabledDigest: String,
)

data class DiscoveryCacheStats(
    val hits: Long,
    val misses: Long,
    val entries: Int,
    val minValidRevision: Long,
    val receipt: LifecycleConsumerReceipt,
)

/**
 * Pure discovery/type-match cache with revision fencing and post-commit lifecycle invalidation.
 * Duplicate lifecycle events (same eventId) are idempotently ignored and counted separately.
 */
class VersionedDiscoveryCache(private val maxEntries: Int = 256) : CapabilityLifecycleConsumer {
    private val cache = ConcurrentHashMap<DiscoveryCacheKey, List<AcquiredCapability>>()
    private val seenEventIds = ConcurrentHashMap.newKeySet<String>()
    private val hits = AtomicLong()
    private val misses = AtomicLong()
    private val received = AtomicLong()
    private val processed = AtomicLong()
    private val duplicateIgnored = AtomicLong()
    private val invalidations = AtomicLong()

    @Volatile
    private var minValidRevision: Long = 0L

    @Volatile
    private var lastEventId: String = ""

    @Volatile
    private var lastSequence: Long = 0L

    fun getOrDiscover(key: DiscoveryCacheKey, loader: () -> List<AcquiredCapability>): Pair<List<AcquiredCapability>, Boolean> {
        if (key.stateRevision < minValidRevision) {
            misses.incrementAndGet()
            return loader() to false
        }
        val existing = cache[key]
        if (existing != null) {
            hits.incrementAndGet()
            return existing to true
        }
        misses.incrementAndGet()
        val computed = loader()
        if (cache.size >= maxEntries) {
            cache.clear()
        }
        // Only cache immutable snapshots matching current or newer revision fence.
        if (key.stateRevision >= minValidRevision) {
            cache[key] = computed
        }
        return computed to false
    }

    @Synchronized
    override fun onLifecycleEvent(event: CapabilityLifecycleEvent) {
        received.incrementAndGet()
        if (!seenEventIds.add(event.eventId)) {
            duplicateIgnored.incrementAndGet()
            return
        }
        processed.incrementAndGet()
        lastEventId = event.eventId
        if (event.sqliteSequence > lastSequence) lastSequence = event.sqliteSequence
        if (event.stateRevision > minValidRevision) minValidRevision = event.stateRevision
        cache.clear()
        invalidations.incrementAndGet()
    }

    fun clearAll() {
        cache.clear()
    }

    fun receipt(): LifecycleConsumerReceipt = LifecycleConsumerReceipt(
        consumerName = "VersionedDiscoveryCache",
        receivedCount = received.get(),
        processedCount = processed.get(),
        duplicateIgnoredCount = duplicateIgnored.get(),
        lastEventId = lastEventId,
        lastSequence = lastSequence,
        invalidationsPerformed = invalidations.get(),
    )

    fun stats(): DiscoveryCacheStats = DiscoveryCacheStats(
        hits = hits.get(),
        misses = misses.get(),
        entries = cache.size,
        minValidRevision = minValidRevision,
        receipt = receipt(),
    )
}

/**
 * Second real lifecycle consumer: records committed capability lifecycle events into an immutable audit log
 * with idempotent duplicate detection, distinguishing event emission from actual consumer handling.
 */
class FdaLifecycleAuditLog : CapabilityLifecycleConsumer {
    private val records = mutableListOf<CapabilityLifecycleEvent>()
    private val seenEventIds = HashSet<String>()
    private var receivedCount = 0L
    private var processedCount = 0L
    private var duplicateIgnoredCount = 0L
    private var lastEventId = ""
    private var lastSequence = 0L

    @Synchronized
    override fun onLifecycleEvent(event: CapabilityLifecycleEvent) {
        receivedCount++
        if (!seenEventIds.add(event.eventId)) {
            duplicateIgnoredCount++
            return
        }
        processedCount++
        lastEventId = event.eventId
        if (event.sqliteSequence > lastSequence) lastSequence = event.sqliteSequence
        records += event
    }

    @Synchronized
    fun events(): List<CapabilityLifecycleEvent> = records.toList()

    @Synchronized
    fun receipt(): LifecycleConsumerReceipt = LifecycleConsumerReceipt(
        consumerName = "FdaLifecycleAuditLog",
        receivedCount = receivedCount,
        processedCount = processedCount,
        duplicateIgnoredCount = duplicateIgnoredCount,
        lastEventId = lastEventId,
        lastSequence = lastSequence,
    )
}

/** Pure Kotlin synchronous post-commit publisher used in non-Spring CLI and tests. */
class CompositeLifecyclePublisher(
    private val consumers: List<CapabilityLifecycleConsumer>,
) : CapabilityLifecyclePublisher {
    private val emittedCount = AtomicLong()

    override fun publish(event: CapabilityLifecycleEvent) {
        emittedCount.incrementAndGet()
        for (consumer in consumers) {
            consumer.onLifecycleEvent(event)
        }
    }

    fun emitted(): Long = emittedCount.get()
}
