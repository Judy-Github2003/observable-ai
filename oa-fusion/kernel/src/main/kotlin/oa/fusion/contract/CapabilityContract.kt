// Gemini 4 Neon, 2026-12-04. Pure Kotlin unified capability network contract (OA-FUSION-02 P1.1).
// Zero Spring dependencies: shared identically by standalone CLI, evaluator, and Spring Modulith host.
package oa.fusion.contract

/** Semantic role, unit, and applicability metadata accompanying a program type. */
data class SemanticSlot(
    val name: String,
    val programType: String,
    val semanticRole: String = "",
    val unit: String = "",
    val scope: String = "general",
) {
    /**
     * Checks compatibility between a provider's declared slot and a requested/upstream slot.
     * Strict on programType; when either side declares a non-blank role, unit, or non-general scope,
     * the counterpart must agree rather than matching purely by scalar type (e.g. Int64 -> Int64).
     */
    fun compatibilityFailure(other: SemanticSlot): CapabilityFailureCode? {
        if (!programType.equals(other.programType, ignoreCase = true)) {
            return CapabilityFailureCode.TYPE_MISMATCH
        }
        if (unit.isNotBlank() && other.unit.isNotBlank() && !unit.equals(other.unit, ignoreCase = true)) {
            return CapabilityFailureCode.UNIT_MISMATCH
        }
        if (semanticRole.isNotBlank() && other.semanticRole.isNotBlank() &&
            !semanticRole.equals(other.semanticRole, ignoreCase = true)
        ) {
            return CapabilityFailureCode.ROLE_MISMATCH
        }
        if (scope.isNotBlank() && other.scope.isNotBlank() &&
            !scope.equals("general", ignoreCase = true) && !other.scope.equals("general", ignoreCase = true) &&
            !scope.equals(other.scope, ignoreCase = true)
        ) {
            return CapabilityFailureCode.SCOPE_MISMATCH
        }
        return null
    }
}

/** Explicit typed + semantic contract for an acquired capability or provider operation. */
data class SemanticContract(
    val inputs: Map<String, SemanticSlot> = emptyMap(),
    val output: SemanticSlot = SemanticSlot("result", "Any"),
    val preconditions: List<String> = emptyList(),
)

/** Explicit lifecycle states distinguishing unverified candidates, active versions, and revoked pins. */
enum class CapabilityLifecycleState { CANDIDATE, ACTIVE, REVOKED }

/** Content-addressed reference to a specific capability version. */
data class CapabilityPinRef(
    val id: String,
    val version: Int,
    val contentHash: String,
)

/**
 * Acquired capability: an executable, versioned, evidence-backed unit discoverable via the unified network.
 * Distinct from MechanismProvider (the software/algorithm component) and CapabilityInvocation (one execution).
 */
data class AcquiredCapability(
    val id: String,
    val version: Int,
    val providerId: String,
    val mechanismId: String,
    val contentHash: String,
    val purpose: String,
    val domain: String,
    val contract: SemanticContract = SemanticContract(),
    val state: CapabilityLifecycleState = CapabilityLifecycleState.ACTIVE,
    val parentPins: List<CapabilityPinRef> = emptyList(),
    val evidenceRefs: List<String> = emptyList(),
    val origin: String = "",
)

/** Explicit failure taxonomy required by OA-FUSION-02 P1.1. */
enum class CapabilityFailureCode {
    NONE,
    AMBIGUOUS,
    UNSOLVABLE,
    BUDGET_EXCEEDED,
    TYPE_MISMATCH,
    UNIT_MISMATCH,
    ROLE_MISMATCH,
    SCOPE_MISMATCH,
    REVOKED,
    DEPENDENCY_REVOKED,
    UNAUTHORIZED,
    DISABLED,
    SYNTAX_ERROR,
    UNAVAILABLE,
    EXECUTION_ERROR,
}

data class TypedArgument(
    val name: String,
    val value: String,
    val programType: String,
    val semanticRole: String = "",
    val unit: String = "",
) {
    fun toSlot(scope: String = "general"): SemanticSlot =
        SemanticSlot(name, programType, semanticRole, unit, scope)
}

data class ExecutionResourceBudget(
    val maxSteps: Int = 512,
    val maxDepth: Int = 6,
    val maxCandidates: Int = 64,
    val maxInputLength: Int = 2048,
)

/** Task goal submitted to the unified capability network (either from external request or another provider). */
data class CapabilityGoal(
    val requestId: String,
    val domain: String,
    val operation: String,
    val purpose: String,
    val rawInput: String,
    val arguments: Map<String, TypedArgument> = emptyMap(),
    val expectedOutput: SemanticSlot? = null,
    val scope: String = "general",
    val budget: ExecutionResourceBudget = ExecutionResourceBudget(),
    val disabledMechanisms: Set<String> = emptySet(),
    val upstreamArtifactRefs: List<String> = emptyList(),
    val metadata: Map<String, String> = emptyMap(),
)

/** Structured FDA trace record produced during discovery, binding, execution, or rejection. */
data class FdaReference(
    val mechanism: String,
    val event: String,
    val inputRefs: List<String> = emptyList(),
    val outputRef: String = "",
    val reason: String = "",
    val contentHash: String = "",
    val version: String = "oa-fusion-02-v1",
)

/** Concrete record of one invocation attempt against a discovered capability. */
data class CapabilityInvocation(
    val invocationId: String,
    val providerId: String,
    val mechanismId: String,
    val capabilityId: String,
    val capabilityVersion: Int,
    val contentHash: String,
    val status: String,
    val value: String = "",
    val outputType: String = "",
    val outputUnit: String = "",
    val outputRole: String = "",
    val failureCode: CapabilityFailureCode = CapabilityFailureCode.NONE,
    val reason: String = "",
    val elapsedNanos: Long = 0L,
    val stepsUsed: Int = 0,
    val parentRefs: List<CapabilityPinRef> = emptyList(),
    val consumedArtifactRefs: List<String> = emptyList(),
    val producedArtifactRef: String = "",
    val evidence: List<String> = emptyList(),
    val fdaEvents: List<FdaReference> = emptyList(),
)

/** Host-provided context allowing providers to inspect state revision, emit FDA events, or invoke peer capabilities. */
interface CapabilityExecutionContext {
    val stateRevision: Long
    val authoritySnapshot: String
    fun emitTrace(event: FdaReference): String
    fun dispatch(subGoal: CapabilityGoal): CapabilityInvocation
    fun <T : Any> attachment(key: String, type: Class<T>): T?
}

/**
 * Mechanism provider: an extensible software/algorithm component registered with the unified network.
 * Adding a new provider requires registering it only in host wiring (CLI list or Spring @Bean),
 * without editing the central dispatcher or request router.
 */
interface MechanismProvider {
    val providerId: String
    val mechanismId: String
    val version: String
    val supportedDomains: Set<String>
    val priority: Int get() = 100

    /**
     * Returns candidate capabilities matching the goal's domain/operation/purpose.
     * Must NOT mutate state or fabricate answers; returning empty means not applicable.
     */
    fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability>

    /** Executes one bound capability candidate under the goal's budget and safety constraints. */
    fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation
}
