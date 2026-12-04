// Gemini 4 Neon, 2026-12-04. Spring Modulith observation module:
// Bridges committed B0/SQLite lifecycle transitions into Spring ApplicationEventPublisher,
// wires real @EventListener consumers (VersionedDiscoveryCache invalidator + FDA lifecycle audit),
// and records non-intrusive invocation metrics without replacing FDA occurrence IDs.
package oa.fusion.observation

import oa.fusion.contract.CapabilityGoal
import oa.fusion.contract.CapabilityInvocation
import oa.fusion.contract.CapabilityLifecycleEvent
import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.contract.InvocationObserver
import oa.fusion.observation.internal.ObservationMetricsStore
import oa.fusion.runtime.FdaLifecycleAuditLog
import oa.fusion.runtime.VersionedDiscoveryCache
import org.springframework.context.ApplicationEventPublisher
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import org.springframework.context.event.EventListener
import java.util.concurrent.atomic.AtomicLong

/**
 * Post-commit bridge from pure-Kotlin LearnedKernel into Spring's synchronous ApplicationEventPublisher.
 * Strictly called ONLY after SQLite connection.commit() succeeds; never fires on rollback or failed writes.
 */
class SpringLifecycleEventBridge(
    private val applicationEventPublisher: ApplicationEventPublisher,
) : CapabilityLifecyclePublisher {
    private val publishedCount = AtomicLong()

    override fun publish(event: CapabilityLifecycleEvent) {
        publishedCount.incrementAndGet()
        applicationEventPublisher.publishEvent(event)
    }

    fun publishedCount(): Long = publishedCount.get()
}

/**
 * Real Spring @EventListener consumers receiving post-commit CapabilityLifecycleEvent instances.
 * Separately counts Spring listener deliveries vs underlying idempotent cache/audit consumption.
 */
class SpringLifecycleEventListeners(
    private val discoveryCache: VersionedDiscoveryCache,
    private val auditLog: FdaLifecycleAuditLog,
) {
    private val springDeliveries = AtomicLong()

    @EventListener
    fun onCapabilityLifecycleEvent(event: CapabilityLifecycleEvent) {
        springDeliveries.incrementAndGet()
        discoveryCache.onLifecycleEvent(event)
        auditLog.onLifecycleEvent(event)
    }

    fun springDeliveries(): Long = springDeliveries.get()
}

/**
 * Non-intrusive invocation metrics observer (counts, latency, errors).
 * Does NOT alter business outputs or replace native FDA occurrence IDs / producer-consumer edges.
 */
class SpringInvocationMetricsObserver : InvocationObserver {
    private val store = ObservationMetricsStore()

    override fun onInvocationComplete(goal: CapabilityGoal, invocation: CapabilityInvocation) {
        val isError = invocation.status != "OK"
        store.record(invocation.mechanismId.ifBlank { invocation.providerId }, isError, invocation.elapsedNanos)
    }

    fun reportLines(): List<String> = store.summaryLines()
}

@Configuration(proxyBeanMethods = false)
class ObservationModuleConfiguration {
    @Bean
    fun versionedDiscoveryCache(): VersionedDiscoveryCache = VersionedDiscoveryCache()

    @Bean
    fun fdaLifecycleAuditLog(): FdaLifecycleAuditLog = FdaLifecycleAuditLog()

    @Bean
    fun springLifecycleEventBridge(publisher: ApplicationEventPublisher): SpringLifecycleEventBridge =
        SpringLifecycleEventBridge(publisher)

    @Bean
    fun springLifecycleEventListeners(
        discoveryCache: VersionedDiscoveryCache,
        auditLog: FdaLifecycleAuditLog,
    ): SpringLifecycleEventListeners = SpringLifecycleEventListeners(discoveryCache, auditLog)

    @Bean
    fun springInvocationMetricsObserver(): SpringInvocationMetricsObserver = SpringInvocationMetricsObserver()
}
