// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P2 (A3/A4/A5) Spring Boot 4.2.0 + Spring Modulith 2.2.0 verification tests.
package oa.fusion.spring

import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.contract.MechanismProvider
import oa.fusion.kernel.LearnedKernel
import oa.fusion.observation.SpringInvocationMetricsObserver
import oa.fusion.observation.SpringLifecycleEventBridge
import oa.fusion.observation.SpringLifecycleEventListeners
import oa.fusion.runtime.FdaLifecycleAuditLog
import oa.fusion.runtime.RunRequest
import oa.fusion.runtime.UnifiedCapabilityNetwork
import oa.fusion.runtime.UnifiedRuntime
import oa.fusion.runtime.VersionedDiscoveryCache
import org.springframework.boot.Banner
import org.springframework.boot.WebApplicationType
import org.springframework.boot.builder.SpringApplicationBuilder
import org.springframework.modulith.core.ApplicationModules
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class SpringModulithIntegrationTest {

    @Test
    fun a4SpringModulithVerifiesRealModuleBoundariesAndZeroCycles() {
        val modules = ApplicationModules.of("oa.fusion")
        modules.verify()
        val names = modules.stream().map { it.identifier.toString() }.toList().toSet()
        assertTrue("contract" in names, "missing contract module: $names")
        assertTrue("kernel" in names, "missing kernel module: $names")
        assertTrue("language" in names, "missing language module: $names")
        assertTrue("runtime" in names, "missing runtime module: $names")
        assertTrue("observation" in names, "missing observation module: $names")
        assertTrue("providers" in names, "missing providers module: $names")
        assertTrue("spring" in names, "missing spring module: $names")
    }

    @Test
    fun a3AndA5SpringDiRegistersProvidersAndDispatchesRealPostCommitLifecycleEvents() {
        val dir = Files.createTempDirectory("oa-fusion-02-spring-")
        try {
            SpringApplicationBuilder(FusionBoot::class.java)
                .web(WebApplicationType.NONE)
                .bannerMode(Banner.Mode.OFF)
                .logStartupInfo(false)
                .run()
                .use { ctx ->
                    val providers = ctx.getBeansOfType(MechanismProvider::class.java)
                    assertEquals(9, providers.size, "Expected 8 core + 1 extension MechanismProvider beans")
                    val network = ctx.getBean(UnifiedCapabilityNetwork::class.java)
                    assertEquals(9, network.providers().size)
                    val cache = ctx.getBean(VersionedDiscoveryCache::class.java)
                    val audit = ctx.getBean(FdaLifecycleAuditLog::class.java)
                    val bridge = ctx.getBean(SpringLifecycleEventBridge::class.java)
                    val listeners = ctx.getBean(SpringLifecycleEventListeners::class.java)
                    val metrics = ctx.getBean(SpringInvocationMetricsObserver::class.java)
                    val publisher = ctx.getBean(CapabilityLifecyclePublisher::class.java)

                    // Execute extension provider discovered solely via Spring DI (A2 + A3)
                    val rt = UnifiedRuntime(network = network)
                    val extRes = rt.run(
                        "spring-ext",
                        RunRequest.Math("invoke range_normalize(value=i64:50[unit=celsius],min=i64:0[unit=celsius],max=i64:200[unit=celsius]) -> Int64[unit=percent,role=normalized_ratio]"),
                    )
                    assertEquals("OK", extRes.status, extRes.reason)
                    assertEquals("25", extRes.value)
                    assertTrue(metrics.reportLines().any { it.contains("EXT-RANGE-NORM") })

                    // Real post-commit Spring ApplicationEventPublisher -> @EventListener consumption (A5)
                    LearnedKernel(dir.resolve("spring-state.sqlite"), publisher).use { kernel ->
                        val ex = kernel.boundedLearningExercise("spring-rule", 1)
                        assertEquals("ACTIVE", ex.activated.status)
                        assertEquals("REVOKED", ex.revoked.status)
                        assertEquals("ACTIVE", ex.restored.status)
                        assertEquals(3L, bridge.publishedCount())
                        assertEquals(3L, listeners.springDeliveries())
                        assertEquals(3L, audit.receipt().processedCount)
                        assertEquals(3L, cache.receipt().invalidationsPerformed)

                        // Failed commit emits 0 Spring events
                        assertEquals("REJECTED", kernel.revoke("missing", 1, "bad", "0".repeat(64)).status)
                        assertEquals(3L, bridge.publishedCount())
                        assertEquals(3L, listeners.springDeliveries())

                        // Duplicate event ignored idempotently by consumers
                        val last = audit.events().last()
                        publisher.publish(last)
                        assertEquals(4L, bridge.publishedCount())
                        assertEquals(4L, listeners.springDeliveries())
                        assertEquals(3L, audit.receipt().processedCount)
                        assertEquals(1L, audit.receipt().duplicateIgnoredCount)
                        assertEquals(1L, cache.receipt().duplicateIgnoredCount)
                    }
                }
        } finally {
            dir.toFile().deleteRecursively()
        }
    }
}
