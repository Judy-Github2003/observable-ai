// Gemini 4 Neon, 2026-12-04. Unified Capability Network dispatcher (OA-FUSION-02 P1.1/P1.2).
// Pure Kotlin (zero Spring imports). Shared identically by standalone CLI and Spring Modulith host.
// Discovers, validates semantic/type/unit/scope contracts, binds, executes, and traces across any
// registered MechanismProvider without central hardcoding of extension providers.
package oa.fusion.runtime

import oa.fusion.contract.AcquiredCapability
import oa.fusion.contract.CapabilityExecutionContext
import oa.fusion.contract.CapabilityFailureCode
import oa.fusion.contract.CapabilityGoal
import oa.fusion.contract.CapabilityInvocation
import oa.fusion.contract.CapabilityLifecycleState
import oa.fusion.contract.FdaReference
import oa.fusion.contract.InvocationObserver
import oa.fusion.contract.MechanismProvider

class UnifiedCapabilityNetwork(
    providers: List<MechanismProvider>,
    val discoveryCache: VersionedDiscoveryCache = VersionedDiscoveryCache(),
    private val invocationObserver: InvocationObserver = InvocationObserver.NOOP,
) {
    private val registeredProviders: List<MechanismProvider> = providers.sortedWith(
        compareBy<MechanismProvider> { it.priority }.thenBy { it.providerId },
    )
    private val providersById: Map<String, MechanismProvider> = registeredProviders.associateBy { it.providerId }

    fun providers(): List<MechanismProvider> = registeredProviders

    internal fun dispatch(
        goal: CapabilityGoal,
        stateRevision: Long,
        authoritySnapshot: String,
        trace: ExecutionTrace,
        attachments: Map<String, Any> = emptyMap(),
        depth: Int = 0,
    ): CapabilityInvocation {
        val start = System.nanoTime()
        if (goal.rawInput.length > goal.budget.maxInputLength) {
            return terminal(
                goal, start, "RESOURCE_LIMIT", CapabilityFailureCode.BUDGET_EXCEEDED, "INPUT_LENGTH",
            ).also { invocationObserver.onInvocationComplete(goal, it) }
        }
        if (depth > goal.budget.maxDepth) {
            trace.emit("CAPABILITY-NETWORK", "REJECTED", goal.upstreamArtifactRefs, reason = "DISPATCH_DEPTH_EXCEEDED")
            return terminal(
                goal, start, "RESOURCE_LIMIT", CapabilityFailureCode.BUDGET_EXCEEDED, "DISPATCH_DEPTH_EXCEEDED",
            ).also { invocationObserver.onInvocationComplete(goal, it) }
        }

        val context = object : CapabilityExecutionContext {
            override val stateRevision: Long = stateRevision
            override val authoritySnapshot: String = authoritySnapshot
            override fun emitTrace(event: FdaReference): String = trace.emit(
                mechanism = event.mechanism,
                event = event.event,
                inputs = event.inputRefs,
                output = event.outputRef,
                reason = event.reason,
                content = event.contentHash.ifBlank { event.outputRef },
                version = event.version,
            )

            override fun dispatch(subGoal: CapabilityGoal): CapabilityInvocation =
                this@UnifiedCapabilityNetwork.dispatch(subGoal, stateRevision, authoritySnapshot, trace, attachments, depth + 1)

            override fun <T : Any> attachment(key: String, type: Class<T>): T? {
                val raw = attachments[key] ?: return null
                return if (type.isInstance(raw)) type.cast(raw) else null
            }
        }

        val cacheKey = DiscoveryCacheKey(
            domain = goal.domain,
            operation = goal.operation,
            purpose = goal.purpose,
            signatureDigest = signatureDigest(goal),
            stateRevision = stateRevision,
            authoritySnapshot = authoritySnapshot,
            disabledDigest = goal.disabledMechanisms.sorted().joinToString(","),
        )

        val (discovered, cacheHit) = discoveryCache.getOrDiscover(cacheKey) {
            val found = mutableListOf<AcquiredCapability>()
            for (provider in registeredProviders) {
                if (goal.domain !in provider.supportedDomains) continue
                found += provider.discover(goal, context)
                if (found.size > goal.budget.maxCandidates) break
            }
            found.take(goal.budget.maxCandidates + 1)
        }

        if (discovered.size > goal.budget.maxCandidates) {
            trace.emit("NETWORK-DISCOVER", "NO_RESULT", goal.upstreamArtifactRefs, reason = "DISCOVERY_CANDIDATE_BUDGET")
            return terminal(
                goal, start, "RESOURCE_LIMIT", CapabilityFailureCode.BUDGET_EXCEEDED, "DISCOVERY_CANDIDATE_BUDGET",
            ).also { invocationObserver.onInvocationComplete(goal, it) }
        }

        if (discovered.isEmpty()) {
            trace.emit(
                "NETWORK-DISCOVER",
                "NO_RESULT",
                goal.upstreamArtifactRefs,
                reason = "NO_PROVIDER_CANDIDATE|cache=${if (cacheHit) "HIT" else "MISS"}",
            )
            return terminal(
                goal, start, "UNRESOLVED", CapabilityFailureCode.UNSOLVABLE, "NO_MATCHING_CAPABILITY_PROVIDER",
            ).also { invocationObserver.onInvocationComplete(goal, it) }
        }

        val discoveryRef = artifactId(
            "network-discovery",
            goal.domain,
            goal.operation,
            goal.purpose,
            discovered.joinToString(",") { "${it.providerId}:${it.id}@${it.version}" },
        )
        trace.emit(
            "NETWORK-DISCOVER",
            "PRODUCED",
            goal.upstreamArtifactRefs,
            discoveryRef,
            "candidates=${discovered.size}|cache=${if (cacheHit) "HIT" else "MISS"}|rev=$stateRevision",
        )

        // Separate discovery from contract binding: verify lifecycle state + program types + semantic roles/units/scope.
        val bound = mutableListOf<Pair<AcquiredCapability, MechanismProvider>>()
        var lastContractFailure: Pair<CapabilityFailureCode, String>? = null
        for (cap in discovered) {
            val provider = providersById[cap.providerId] ?: continue
            if (cap.state == CapabilityLifecycleState.REVOKED) {
                lastContractFailure = CapabilityFailureCode.REVOKED to "CAPABILITY_REVOKED"
                trace.emit("NETWORK-BIND", "REJECTED", listOf(discoveryRef), reason = "REVOKED:${cap.id}@${cap.version}")
                continue
            }
            if (cap.state != CapabilityLifecycleState.ACTIVE) {
                lastContractFailure = CapabilityFailureCode.UNAUTHORIZED to "CAPABILITY_NOT_ACTIVE"
                trace.emit("NETWORK-BIND", "REJECTED", listOf(discoveryRef), reason = "NOT_ACTIVE:${cap.id}@${cap.version}")
                continue
            }
            val mismatch = checkContract(goal, cap)
            if (mismatch != null) {
                lastContractFailure = mismatch
                trace.emit("NETWORK-BIND", "REJECTED", listOf(discoveryRef), reason = "${mismatch.first.name}:${mismatch.second}")
                continue
            }
            bound += cap to provider
        }

        if (bound.isEmpty()) {
            val (code, reason) = lastContractFailure ?: (CapabilityFailureCode.UNSOLVABLE to "NO_BOUND_CAPABILITY")
            val status = if (code in setOf(
                    CapabilityFailureCode.TYPE_MISMATCH,
                    CapabilityFailureCode.UNIT_MISMATCH,
                    CapabilityFailureCode.ROLE_MISMATCH,
                    CapabilityFailureCode.SCOPE_MISMATCH,
                    CapabilityFailureCode.REVOKED,
                    CapabilityFailureCode.UNAUTHORIZED,
                )
            ) "REJECTED" else "UNRESOLVED"
            return terminal(goal, start, status, code, reason).also { invocationObserver.onInvocationComplete(goal, it) }
        }

        // Conservative selection: group by provider priority; if >1 distinct capability ties at best priority -> AMBIGUOUS.
        val bestPriority = bound.minOf { it.second.priority }
        val topCandidates = bound.filter { it.second.priority == bestPriority }
        if (topCandidates.map { it.first.contentHash }.distinct().size > 1) {
            trace.emit(
                "NETWORK-BIND",
                "REJECTED",
                listOf(discoveryRef),
                reason = "AMBIGUOUS_CAPABILITY_PROVIDERS:${topCandidates.joinToString(",") { it.first.id }}",
            )
            return terminal(goal, start, "UNRESOLVED", CapabilityFailureCode.AMBIGUOUS, "AMBIGUOUS_CAPABILITY_PROVIDERS")
                .also { invocationObserver.onInvocationComplete(goal, it) }
        }

        val (selectedCap, selectedProvider) = topCandidates.first()
        val bindRef = artifactId("network-bind", discoveryRef, selectedCap.id, selectedCap.version.toString(), selectedCap.contentHash)
        trace.emit(
            "NETWORK-BIND",
            "CONSUMED",
            listOf(discoveryRef),
            reason = "provider=${selectedProvider.providerId}|cap=${selectedCap.id}@${selectedCap.version}",
        )
        trace.emit(
            "NETWORK-BIND",
            "PRODUCED",
            listOf(discoveryRef),
            bindRef,
            "provider=${selectedProvider.providerId}|mech=${selectedCap.mechanismId}",
        )

        val invocation = trace.within(selectedCap.mechanismId, goal.upstreamArtifactRefs + listOf(bindRef), "UNIFIED_DISPATCH") {
            selectedProvider.invoke(
                goal.copy(upstreamArtifactRefs = (goal.upstreamArtifactRefs + listOf(bindRef)).distinct()),
                selectedCap,
                context,
            )
        }
        invocationObserver.onInvocationComplete(goal, invocation)
        return invocation
    }

    private fun checkContract(goal: CapabilityGoal, cap: AcquiredCapability): Pair<CapabilityFailureCode, String>? {
        val contract = cap.contract
        if (contract.inputs.isNotEmpty()) {
            // Validate declared inputs when the goal supplies structured arguments.
            for ((slotName, declaredSlot) in contract.inputs) {
                val supplied = goal.arguments[slotName]
                    ?: return CapabilityFailureCode.SYNTAX_ERROR to "MISSING_ARGUMENT_$slotName"
                val fail = declaredSlot.compatibilityFailure(supplied.toSlot(goal.scope))
                if (fail != null) return fail to "${fail.name}_ON_$slotName"
            }
            val unexpected = goal.arguments.keys - contract.inputs.keys
            if (unexpected.isNotEmpty()) {
                return CapabilityFailureCode.SYNTAX_ERROR to "UNEXPECTED_ARGUMENTS_${unexpected.sorted().joinToString(",")}"
            }
        }
        val expectedOut = goal.expectedOutput
        if (expectedOut != null && contract.output.programType != "Any") {
            val fail = contract.output.compatibilityFailure(expectedOut)
            if (fail != null) return fail to "${fail.name}_ON_OUTPUT"
        }
        return null
    }

    private fun signatureDigest(goal: CapabilityGoal): String {
        val argsSig = goal.arguments.toSortedMap().entries.joinToString(";") { (k, v) ->
            "$k:${v.programType}:${v.semanticRole}:${v.unit}"
        }
        val outSig = goal.expectedOutput?.let { "${it.programType}:${it.semanticRole}:${it.unit}:${it.scope}" }.orEmpty()
        return artifactId("sig", goal.domain, goal.operation, goal.purpose, goal.scope, argsSig, outSig)
    }

    private fun terminal(
        goal: CapabilityGoal,
        start: Long,
        status: String,
        code: CapabilityFailureCode,
        reason: String,
    ) = CapabilityInvocation(
        invocationId = "${goal.requestId}/inv/network",
        providerId = "unified-capability-network",
        mechanismId = "CAPABILITY-NETWORK",
        capabilityId = "",
        capabilityVersion = 0,
        contentHash = "",
        status = status,
        failureCode = code,
        reason = reason,
        elapsedNanos = System.nanoTime() - start,
        consumedArtifactRefs = goal.upstreamArtifactRefs,
    )
}
