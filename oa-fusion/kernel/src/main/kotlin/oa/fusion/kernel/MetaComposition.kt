// Codex，2026-12-04。X10 使用已有 B0 登记、发现、类型验证、解释和撤销门禁。
package oa.fusion.kernel

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityActivationService
import logic.capability.CapabilityCallObservation
import logic.capability.CapabilityComposer
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityExecutionService
import logic.capability.CapabilityInterpreter
import logic.capability.CapabilityVerificationService
import logic.capability.CanonicalJson
import logic.capability.ComposedCandidate
import logic.capability.DependencyPin
import logic.capability.EvalBudget
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.InMemoryResolver
import logic.capability.SqliteCapabilityRegistry
import logic.capability.TrustedSuiteRegistry
import logic.capability.TrustedVerificationSuite
import logic.capability.VerificationCase
import logic.capability.VerificationSource
import logic.capability.collectDependencies
import logic.capability.typeOfValue

/** These values come from completed interpreter calls, independently of the candidate's static pins. */
data class MetaParentUse(val pin: DependencyPin, val arguments: Map<String, CapValue>, val value: CapValue)

data class MetaCompositionResult(
    val status: String,
    val value: CapValue? = null,
    val reason: String = "",
    val mode: String = "",
    val planId: String = "",
    val generated: Int = 0,
    val parents: List<MetaParentUse> = emptyList(),
    val bridgedArgument: String = "",
)

/** The caller owns the existing LearnedKernel lock and SQLite connection. */
internal class MetaComposition(private val registry: SqliteCapabilityRegistry) {
    private companion object {
        val identifier = Regex("[A-Za-z][A-Za-z0-9_.-]{0,63}")
        const val capacity = 48
        const val teaching = "x10_typed_teaching"
        const val persistent = "x10_typed_persisted"
        val executionBudget = EvalBudget(512, 8)
    }

    private data class TypedEntry(val definition: CapabilityDefinition, val purpose: String?, val origin: String, val bridge: String)
    private data class Search(
        val failure: MetaCompositionResult? = null,
        val candidate: ComposedCandidate? = null,
        val active: List<CapabilityDefinition> = emptyList(),
        val generated: Int = 0,
    )

    fun teach(definition: CapabilityDefinition, cases: List<VerificationCase>, purpose: String?): LearningReceipt {
        if (!validIdentifier(definition.id) || definition.version < 1 || purpose != null && !validIdentifier(purpose) ||
            !validContract(definition.inputs, definition.output) || collectDependencies(definition.body).isNotEmpty()) {
            return invalid(definition.id, definition.version, "INVALID_X10_TEACHING_CONTRACT")
        }
        return registerVerified(definition, cases, provenance(teaching, purpose), teaching)
    }

    fun ordinary(purpose: String, arguments: Map<String, CapValue>, output: CapType): MetaCompositionResult {
        val inputs = argumentTypes(purpose, arguments, output) ?: return denied("INVALID_TYPED_GOAL")
        val revision = registry.lastEventSequence()
        val entries = registry.x10Activations(capacity + 1)
        if (entries.size > capacity) return denied("COMPOSITION_INVENTORY_BUDGET", "RESOURCE_LIMIT")
        val matches = entries.mapNotNull { (id, version) -> entry(id, version) }.filter { it.purpose == purpose }
        if (matches.isEmpty()) return executeSearch(arguments, inputs, output, null, revision)

        val compatible = matches.filter { it.definition.inputs == inputs && it.definition.output == output }
        if (compatible.isEmpty()) return denied("INCOMPATIBLE_TYPED_GOAL")
        // Goals with a recorded activation use an exact version. A revoked or broken pin is visible as a failure.
        val latest = compatible.groupBy { it.definition.id }.map { (_, versions) ->
            versions.maxBy { it.definition.version }
        }
        if (latest.size != 1) return denied("AMBIGUOUS_TYPED_GOAL", "UNRESOLVED")
        val found = latest.single()
        val calls = mutableListOf<CapabilityCallObservation>()
        val executed = CapabilityExecutionService(registry).executeActive(
            found.definition.id, found.definition.version, known(arguments), executionBudget, calls::add,
        )
        val mode = if (found.origin == persistent) "PERSISTED" else "TAUGHT"
        val planId = CanonicalJson.astHash(found.definition.body)
        if (registry.lastEventSequence() != revision) return denied("CAPABILITY_STATE_CHANGED")
        return outcome(executed.result, executed.code, mode, planId, 0, calls, found.bridge)
    }

    fun manual(purpose: String, arguments: Map<String, CapValue>, output: CapType,
               first: DependencyPin, second: DependencyPin): MetaCompositionResult {
        val inputs = argumentTypes(purpose, arguments, output) ?: return denied("INVALID_TYPED_GOAL")
        return executeSearch(arguments, inputs, output, first to second, registry.lastEventSequence())
    }

    fun persist(id: String, version: Int, purpose: String, arguments: Map<String, CapValue>, output: CapType,
                verificationInputs: List<Map<String, CapValue>>): LearningReceipt {
        val inputs = argumentTypes(purpose, arguments, output)
        if (!validIdentifier(id) || version < 1 || inputs == null || verificationInputs.size !in 4..32 ||
            verificationInputs.toSet().size != verificationInputs.size ||
            verificationInputs.any { argumentTypes(purpose, it, output) != inputs }) {
            return invalid(id, version, "INVALID_COMPOSITION_VERIFICATION_INPUTS")
        }
        val revision = registry.lastEventSequence()
        val search = search(inputs, output, null)
        val plan = search.candidate ?: return invalid(id, version, search.failure?.reason.orEmpty())
        val downstream = plan.body as Expr.Call
        val bridge = downstream.args.entries.single { it.value is Expr.Call }
        val upstream = bridge.value as Expr.Call
        // The witness evaluates the two active parent versions separately. It is an equivalence check,
        // with no access to the requested C answer, training labels for C, or the evaluator.
        val cases = verificationInputs.mapIndexed { index, values ->
            val expected = independentlyCompose(upstream, downstream, values)
                ?: return invalid(id, version, "PARENT_EQUIVALENCE_UNAVAILABLE")
            VerificationCase("derived-" + (index + 1), values, EvalResult.Known(expected))
        }
        if (registry.lastEventSequence() != revision) return invalid(id, version, "CAPABILITY_STATE_CHANGED")
        val definition = CapabilityDefinition(id, version, inputs, output, downstream)
        val publication = registerVerified(definition, cases, provenance(persistent, purpose, bridge.key), persistent)
        return publication.copy(generated = search.generated, rule = plan.canonical)
    }

    fun restore(id: String, fromVersion: Int, toVersion: Int, cases: List<VerificationCase>): LearningReceipt {
        val previous = entry(id, fromVersion)
        if (previous == null || previous.origin != teaching || toVersion <= fromVersion ||
            registry.readRevocation(id, fromVersion) == null) {
            return invalid(id, toVersion, "SOURCE_MUST_BE_REVOKED_TYPED_PARENT")
        }
        // Restoring is issuance of a new version. Any composition pinned to the revoked version stays invalid.
        val definition = previous.definition.copy(version = toVersion)
        return registerVerified(definition, cases, provenance(teaching, previous.purpose), teaching)
    }

    private fun executeSearch(arguments: Map<String, CapValue>, inputs: Map<String, CapType>,
                              output: CapType, ordered: Pair<DependencyPin, DependencyPin>?, revision: Long): MetaCompositionResult {
        val search = search(inputs, output, ordered)
        val candidate = search.candidate ?: return requireNotNull(search.failure)
        val mode = if (ordered == null) "AUTONOMOUS" else "MANUAL_REFERENCE"
        val downstream = candidate.body as Expr.Call
        val childName = downstream.args.entries.single { it.value is Expr.Call }.key
        val calls = mutableListOf<CapabilityCallObservation>()
        // The pure execution sees only versions that passed the real registry's active/dependency checks.
        val evaluator = CapabilityInterpreter(InMemoryResolver(search.active))
        val result = evaluator.execute(CapabilityDefinition("__x10_ephemeral", 1, inputs, output, downstream),
            known(arguments), executionBudget, calls::add)
        if (registry.lastEventSequence() != revision) return denied("CAPABILITY_STATE_CHANGED")
        return outcome(result, null, mode, candidate.astHash, search.generated, calls, childName)
    }

    private fun search(inputs: Map<String, CapType>, output: CapType,
                       ordered: Pair<DependencyPin, DependencyPin>?): Search {
        val identities = registry.x10Activations(capacity + 1)
        if (identities.size > capacity) return Search(failure = denied("COMPOSITION_INVENTORY_BUDGET", "RESOURCE_LIMIT"))
        // Validate only X10 typed ancestors through the shared gate, then freeze the result for this search.
        val eligible = identities.mapNotNull { (id, version) -> entry(id, version) }
            .filter { it.origin == teaching }.map { it.definition }
        val active = registry.activeCapabilities(eligible.map { it.id to it.version })
        if (ordered != null) {
            val pins = active.map { DependencyPin(it.id, it.version, it.contentHash()) }.toSet()
            if (ordered.first !in pins || ordered.second !in pins) return Search(failure = denied("MANUAL_PARENT_NOT_ACTIVE"))
        }
        val result = CapabilityComposer().pipelines(inputs, output, active, ordered)
        return when {
            result.truncated -> Search(failure = denied("COMPOSITION_SEARCH_BUDGET", "RESOURCE_LIMIT").copy(generated = result.generated))
            result.plans.isEmpty() -> Search(failure = denied("NO_COMPOSITION", "UNRESOLVED").copy(generated = result.generated))
            result.plans.size != 1 -> Search(failure = denied("COMPETING_TYPED_COMPOSITIONS", "UNRESOLVED").copy(generated = result.generated))
            else -> Search(candidate = result.plans.single(), active = active, generated = result.generated)
        }
    }

    private fun independentlyCompose(first: Expr.Call, second: Expr.Call, input: Map<String, CapValue>): CapValue? {
        val upstream = first.args.mapValues { (_, expr) -> input.getValue((expr as Expr.Arg).name) }
        val transferred = executeParent(first, upstream) ?: return null
        val downstream = second.args.mapValues { (_, expr) ->
            if (expr is Expr.Call) transferred else input.getValue((expr as Expr.Arg).name)
        }
        return executeParent(second, downstream)
    }

    private fun executeParent(call: Expr.Call, input: Map<String, CapValue>): CapValue? {
        if (registry.inspect(call.id, call.version).contentHash != call.bodyHash) return null
        val result = CapabilityExecutionService(registry).executeActive(call.id, call.version, known(input), executionBudget)
        return (result.result as? EvalResult.Known)?.value
    }

    private fun registerVerified(definition: CapabilityDefinition, cases: List<VerificationCase>,
                                 provenance: String, source: String): LearningReceipt {
        val id = definition.id
        val version = definition.version
        if (cases.size !in 4..32 || cases.any { example ->
                argumentTypes("case", example.inputs, definition.output) != definition.inputs ||
                    (example.expected as? EvalResult.Known)?.value?.let(::typeOfValue) != definition.output
            }) return invalid(id, version, "INVALID_X10_VERIFICATION_CASES")
        val proposal = registry.propose(definition, provenance)
        val hash = proposal.contentHash
        if (!proposal.ok || hash == null) return invalid(id, version, proposal.code ?: "X10_PROPOSAL_FAILED")
        if (registry.readProvenance(id, version) != provenance) return invalid(id, version, "X10_PROVENANCE_CONFLICT")
        val suite = try {
            TrustedVerificationSuite.create("x10-" + hash.take(32), 1, cases)
        } catch (_: IllegalArgumentException) {
            return invalid(id, version, "INVALID_X10_VERIFICATION_SUITE")
        }
        val suites = TrustedSuiteRegistry()
        suites.register(suite, VerificationSource.IMPLEMENTER_RUN)
        val verified = CapabilityVerificationService(registry, suites, allowScalarOutput = true)
            .verify(id, version, suite.suiteId, suite.suiteVersion, executionBudget)
        val receipt = LearningReceipt("REJECTED", id, version, hash,
            verified.code ?: verified.outcome.code.orEmpty(), verified = verified.outcome.passedCount,
            verificationCount = verified.outcome.caseCount, verificationRunId = verified.runId.orEmpty(),
            evidenceHash = suite.suiteHash, source = source)
        val runId = verified.runId ?: return receipt
        if (!verified.recorded || !verified.outcome.ok) return receipt
        val activation = CapabilityActivationService(registry, suites).activate(id, version, runId)
        return if (activation.ok) receipt.copy(status = "ACTIVE", reason = "", activationId = activation.activationId.orEmpty())
        else receipt.copy(reason = activation.code ?: "X10_ACTIVATION_FAILED")
    }

    private fun entry(id: String, version: Int): TypedEntry? {
        val raw = registry.readProvenance(id, version) ?: return null
        val data = Json.parseToJsonElement(raw) as? JsonObject ?: return null
        val origin = data["acquisition_method"]?.jsonPrimitive?.contentOrNull ?: return null
        if (data["x10_profile"]?.jsonPrimitive?.contentOrNull != "oa_x10_v1" || origin !in setOf(teaching, persistent)) return null
        val definition = registry.inspectSelf(id, version).definition ?: return null
        return TypedEntry(definition, data["purpose"]?.jsonPrimitive?.contentOrNull, origin,
            data["bridge_argument"]?.jsonPrimitive?.contentOrNull.orEmpty())
    }

    private fun provenance(origin: String, purpose: String?, bridge: String? = null): String = buildJsonObject {
        put("x10_profile", "oa_x10_v1")
        put("acquisition_method", origin)
        if (purpose != null) put("purpose", purpose)
        if (bridge != null) put("bridge_argument", bridge)
    }.toString()

    private fun outcome(result: EvalResult?, reason: String?, mode: String, planId: String, generated: Int,
                        calls: List<CapabilityCallObservation>, bridge: String): MetaCompositionResult {
        val parents = calls.mapNotNull { observation ->
            val value = (observation.result as? EvalResult.Known)?.value ?: return@mapNotNull null
            val inputs = observation.arguments.mapValues { (_, argument) ->
                (argument as? EvalResult.Known)?.value ?: return@mapNotNull null
            }
            MetaParentUse(observation.pin, inputs, value)
        }
        if (result is EvalResult.Known && bridge.isNotEmpty() &&
            (parents.size != 2 || parents[1].arguments[bridge] != parents[0].value)) {
            return denied("COMPOSITION_CONSUMPTION_NOT_OBSERVED")
        }
        return when (result) {
            is EvalResult.Known -> MetaCompositionResult("OK", result.value, "", mode, planId, generated, parents, bridge)
            is EvalResult.Unknown -> MetaCompositionResult("UNRESOLVED", reason = result.reason, mode = mode,
                planId = planId, generated = generated, parents = parents, bridgedArgument = bridge)
            is EvalResult.Error -> MetaCompositionResult("REJECTED", reason = result.code, mode = mode,
                planId = planId, generated = generated, parents = parents, bridgedArgument = bridge)
            null -> MetaCompositionResult("REJECTED", reason = reason ?: "COMPOSITION_NOT_EXECUTED", mode = mode,
                planId = planId, generated = generated)
        }
    }

    private fun known(values: Map<String, CapValue>): Map<String, EvalResult> = values.mapValues { EvalResult.Known(it.value) }

    private fun argumentTypes(purpose: String, arguments: Map<String, CapValue>, output: CapType): Map<String, CapType>? {
        if (!validIdentifier(purpose) || arguments.size !in 1..4) return null
        val types = arguments.mapValues { (_, value) ->
            if (value is CapValue.Str && value.value.length > 128) return null
            typeOfValue(value) ?: return null
        }
        return types.takeIf { validContract(it, output) }
    }

    private fun validIdentifier(value: String) = identifier.matches(value)
    private fun validContract(inputs: Map<String, CapType>, output: CapType): Boolean =
        inputs.size in 1..4 && output !is CapType.Record &&
            inputs.all { (name, type) -> validIdentifier(name) && type !is CapType.Record }

    private fun invalid(id: String, version: Int, reason: String) = LearningReceipt("REJECTED", id, version, reason = reason)
    private fun denied(reason: String, status: String = "REJECTED") = MetaCompositionResult(status, reason = reason)
}
