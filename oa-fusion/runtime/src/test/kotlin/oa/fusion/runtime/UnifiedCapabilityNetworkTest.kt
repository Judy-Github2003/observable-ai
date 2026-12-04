// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 A1/A2/A5/A6/A7 pure-Kotlin verification test suite.
package oa.fusion.runtime

import oa.fusion.contract.AcquiredCapability
import oa.fusion.contract.CapabilityExecutionContext
import oa.fusion.contract.CapabilityFailureCode
import oa.fusion.contract.CapabilityGoal
import oa.fusion.contract.CapabilityInvocation
import oa.fusion.contract.CapabilityLifecycleState
import oa.fusion.contract.FdaReference
import oa.fusion.contract.MechanismProvider
import oa.fusion.contract.SemanticContract
import oa.fusion.contract.SemanticSlot
import oa.fusion.kernel.GenericRangeNormalizationProvider
import oa.fusion.kernel.LearnedKernel
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class UnifiedCapabilityNetworkTest {

    @Test
    fun a1AndA6FourDomainsAndCrossMechanismConsumptionThroughSharedNetwork() {
        val runtime = UnifiedRuntime()
        val traceEvents = mutableListOf<TraceEvent>()

        // Frozen four-domain baseline checks (A6)
        assertEquals(RunResult("OK", "9007199254740991"), runtime.run("m1", RunRequest.Math("9007199254740993 - 2")).copy(evidence = emptyList()))
        assertEquals(RunResult("OK", "true"), runtime.run("l1", RunRequest.Logic("true AND (false OR true)")).copy(evidence = emptyList()))
        assertEquals(RunResult("OK", "3"), runtime.run("c1", RunRequest.Code("LET x = 5 IN x - 2")).copy(evidence = emptyList()))

        // Cross-mechanism L2G -> FormalCalculationProvider consumption via UnifiedCapabilityNetwork (A1)
        val sem = runtime.run("s1", RunRequest.Semantic("甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？"), observer = traceEvents::add)
        assertEquals("OK", sem.status)
        assertEquals("3", sem.value)
        assertTrue(traceEvents.any { it.mechanism == "NETWORK-DISCOVER" && it.event == "PRODUCED" })
        assertTrue(traceEvents.any { it.mechanism == "NETWORK-BIND" && it.event == "CONSUMED" })
        assertTrue(traceEvents.any { it.mechanism == "ES-FORMAL" && it.event == "PRODUCED" })
        assertTrue(traceEvents.any { it.mechanism == "L2G-BRIDGE" && it.event == "PRODUCED" })

        // IOC + PG + DMRV + X11 Diagnostic all via shared network
        val ioc = runtime.run("ioc1", RunRequest.Math("derive Density(block) from Mass(block)=10 kg; Volume(block)=2 m3"))
        assertEquals("OK", ioc.status)
        assertEquals("5 kg/m3", ioc.value)

        val pg = runtime.run("pg1", RunRequest.Math("predict 5 from 0:1,1:3,2:5,3:7"))
        assertEquals("OK", pg.status)
        assertEquals("11", pg.value)

        val diag = runtime.run("diag1", RunRequest.Logic("diagnose RETRIEVAL"))
        assertEquals("OK", diag.status)
        assertTrue(diag.value.contains(":"))

        // Trace OFF vs Trace ON functional equivalence (A7)
        val traceOff = runtime.run("eq-off", RunRequest.Semantic("甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？"))
        val traceOnEvents = mutableListOf<TraceEvent>()
        val traceOn = runtime.run("eq-on", RunRequest.Semantic("甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？"), observer = traceOnEvents::add)
        assertEquals(traceOff.status, traceOn.status)
        assertEquals(traceOff.value, traceOn.value)
        assertEquals(traceOff.reason, traceOn.reason)
        assertTrue(traceOnEvents.isNotEmpty())
    }

    @Test
    fun a2ExtensibilityRequiresZeroCentralRouterEdits() {
        // Without extension provider registered, generic invoke returns UNRESOLVED
        val baseRuntime = UnifiedRuntime()
        val req = RunRequest.Math("invoke range_normalize(value=i64:75[unit=celsius],min=i64:0[unit=celsius],max=i64:100[unit=celsius]) -> Int64[unit=percent,role=normalized_ratio]")
        val missing = baseRuntime.run("ext-miss", req)
        assertEquals("UNRESOLVED", missing.status)
        assertEquals("NO_MATCHING_CAPABILITY_PROVIDER", missing.reason)

        // Register GenericRangeNormalizationProvider purely in host provider list -> discovered, bound, executed!
        val extRuntime = UnifiedRuntime.withProviders(CoreCapabilityProviders.defaults() + GenericRangeNormalizationProvider())
        val events = mutableListOf<TraceEvent>()
        val ok = extRuntime.run("ext-ok", req, observer = events::add)
        assertEquals("OK", ok.status, ok.reason)
        assertEquals("75", ok.value)
        assertTrue(events.any { it.mechanism == "EXT-RANGE-NORM" && it.event == "PRODUCED" })
        assertTrue(events.any { it.mechanism == "NETWORK-BIND" && it.reason.contains("provider-ext-range-normalization") })

        // Unit mismatch & invalid bounds safety checks
        val unitErr = extRuntime.run(
            "ext-unit",
            RunRequest.Math("invoke range_normalize(value=i64:75[unit=celsius],min=i64:0[unit=fahrenheit],max=i64:100[unit=celsius]) -> Int64[unit=percent]"),
        )
        assertEquals("REJECTED", unitErr.status)
        assertEquals("INCONSISTENT_INPUT_UNITS", unitErr.reason)

        // Ad-hoc custom provider added purely at runtime without touching any source class in oa.fusion.runtime
        val customProvider = object : MechanismProvider {
            override val providerId = "provider-adhoc-test"
            override val mechanismId = "ADHOC-TEST"
            override val version = "1"
            override val supportedDomains = setOf("CODE")
            override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext) =
                if (goal.operation == "invoke" && goal.purpose == "double_int") listOf(
                    AcquiredCapability(
                        id = "adhoc.double", version = 1, providerId = providerId, mechanismId = mechanismId,
                        contentHash = "0".repeat(64), purpose = "double_int", domain = "CODE",
                        contract = SemanticContract(
                            inputs = mapOf("n" to SemanticSlot("n", "Int64")),
                            output = SemanticSlot("out", "Int64"),
                        ),
                        state = CapabilityLifecycleState.ACTIVE,
                    ),
                ) else emptyList()

            override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
                val n = goal.arguments.getValue("n").value.toLong()
                val ref = "adhoc:${n * 2}"
                context.emitTrace(FdaReference(mechanismId, "PRODUCED", goal.upstreamArtifactRefs, ref, "DOUBLED"))
                return CapabilityInvocation(
                    invocationId = "${goal.requestId}/adhoc", providerId = providerId, mechanismId = mechanismId,
                    capabilityId = selected.id, capabilityVersion = 1, contentHash = selected.contentHash,
                    status = "OK", value = (n * 2).toString(), failureCode = CapabilityFailureCode.NONE,
                    producedArtifactRef = ref, evidence = listOf(ref),
                )
            }
        }
        val adhocRuntime = UnifiedRuntime.withProviders(CoreCapabilityProviders.defaults() + customProvider)
        val adhocRes = adhocRuntime.run("adhoc-1", RunRequest.Code("invoke double_int(n=i64:21) -> Int64"))
        assertEquals("OK", adhocRes.status)
        assertEquals("42", adhocRes.value)
    }

    @Test
    fun a5PostCommitLifecycleEventsInvalidateVersionedCacheAndIgnoreDuplicates() {
        val dir = Files.createTempDirectory("oa-fusion-02-lc-")
        val cache = VersionedDiscoveryCache()
        val audit = FdaLifecycleAuditLog()
        val pub = CompositeLifecyclePublisher(listOf(cache, audit))
        val network = UnifiedCapabilityNetwork(CoreCapabilityProviders.defaults(), cache)
        try {
            val db = dir.resolve("lc.sqlite")
            LearnedKernel(db, pub).use { kernel ->
                val runtime = UnifiedRuntime(learner = kernel, network = network)
                val ex = kernel.boundedLearningExercise("lc-unit", 1, purpose = "lc-unit")
                assertEquals("ACTIVE", ex.activated.status)
                assertEquals("REVOKED", ex.revoked.status)
                assertEquals("ACTIVE", ex.restored.status)
                // 3 committed lifecycle events: ACTIVATED v1, REVOKED v1, RESTORED v2
                assertEquals(3L, audit.receipt().processedCount)
                assertEquals(3L, cache.receipt().invalidationsPerformed)

                // Failed revocation emits 0 events
                assertEquals("REJECTED", kernel.revoke("missing", 1, "bad", "0".repeat(64)).status)
                assertEquals(3L, audit.receipt().processedCount)

                // Discovery cache hits on same revision, then clears after duplicate-free real revocation
                val q = RunRequest.Logic("query lc-unit(generation=holdout,source=hot,state=valid)")
                assertEquals("OK", runtime.run("q1", q).status)
                assertEquals("OK", runtime.run("q2", q).status)
                assertTrue(cache.stats().hits >= 1L)

                // Duplicate replay of last event is ignored idempotently
                val lastEv = audit.events().last()
                pub.publish(lastEv)
                assertEquals(1L, cache.receipt().duplicateIgnoredCount)
                assertEquals(1L, audit.receipt().duplicateIgnoredCount)
                assertEquals(3L, audit.receipt().processedCount)
            }
        } finally {
            dir.toFile().deleteRecursively()
        }
    }
}
