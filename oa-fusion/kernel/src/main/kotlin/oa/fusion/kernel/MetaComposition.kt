// Codex，2026-12-04。X10 使用已有 B0 登记、发现、类型验证、解释和撤销门禁。
// Gemini 4 Neon，2026-12-04。OA-FUSION-02 P1/P3：扩展显式语义角色/单位/作用域合同、
// 允许已验证并持久化的组合能力 C=A+B 作为合法父能力递归参与 E=C+D 组合，并验证真实多级父消费与传递撤销。
package oa.fusion.kernel

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import logic.capability.ActivationGate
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

/** Optional semantic role/unit/scope descriptor attached to a typed capability parameter or output. */
data class SlotSemantics(
    val role: String = "",
    val unit: String = "",
    val scope: String = "general",
) {
    fun isDeclared(): Boolean = role.isNotBlank() || unit.isNotBlank() ||
        (scope.isNotBlank() && !scope.equals("general", ignoreCase = true))

    /**
     * Checks whether this slot is compatible with another slot.
     * Whenever BOTH sides declare a role/unit/non-general scope, they must match.
     * In strict mode (used when a goal or bridge explicitly demands a role/unit), an undeclared
     * counterpart is rejected conservatively so untyped/unrelated distractors cannot slip through.
     */
    fun compatibleWith(other: SlotSemantics, requireBothWhenEitherDeclared: Boolean = false): Boolean {
        if (unit.isNotBlank() && other.unit.isNotBlank()) {
            if (!unit.equals(other.unit, ignoreCase = true)) return false
        } else if (requireBothWhenEitherDeclared && (unit.isNotBlank() != other.unit.isNotBlank())) {
            return false
        }
        if (role.isNotBlank() && other.role.isNotBlank()) {
            if (!role.equals(other.role, ignoreCase = true)) return false
        } else if (requireBothWhenEitherDeclared && (role.isNotBlank() != other.role.isNotBlank())) {
            return false
        }
        val s1 = scope.ifBlank { "general" }
        val s2 = other.scope.ifBlank { "general" }
        if (!s1.equals("general", ignoreCase = true) && !s2.equals("general", ignoreCase = true) &&
            !s1.equals(s2, ignoreCase = true)
        ) {
            return false
        }
        return true
    }
}

/** Explicit semantic profile paired with a typed capability or composition goal. */
data class TypedSemanticProfile(
    val inputs: Map<String, SlotSemantics> = emptyMap(),
    val output: SlotSemantics = SlotSemantics(),
) {
    fun isDeclared(): Boolean = output.isDeclared() || inputs.values.any { it.isDeclared() }
}

/** These values come from completed interpreter calls, independently of the candidate's static pins. */
data class MetaParentUse(
    val pin: DependencyPin,
    val arguments: Map<String, CapValue>,
    val value: CapValue,
    val depth: Int = 1,
    val origin: String = "",
)

data class MetaCompositionResult(
    val status: String,
    val value: CapValue? = null,
    val reason: String = "",
    val mode: String = "",
    val planId: String = "",
    val generated: Int = 0,
    val parents: List<MetaParentUse> = emptyList(),
    val bridgedArgument: String = "",
    val compositionDepth: Int = 1,
)

/** The caller owns the existing LearnedKernel lock and SQLite connection. */
internal class MetaComposition(private val registry: SqliteCapabilityRegistry) {
    private companion object {
        val identifier = Regex("[A-Za-z][A-Za-z0-9_.-]{0,63}")
        const val capacity = 48
        const val maxRecursionLevel = 4
        const val teaching = "x10_typed_teaching"
        const val persistent = "x10_typed_persisted"
        val executionBudget = EvalBudget(512, 8)
    }

    private data class TypedEntry(
        val definition: CapabilityDefinition,
        val purpose: String?,
        val origin: String,
        val bridge: String,
        val semantics: TypedSemanticProfile?,
        val level: Int,
    )

    private data class Search(
        val failure: MetaCompositionResult? = null,
        val candidate: ComposedCandidate? = null,
        val active: List<CapabilityDefinition> = emptyList(),
        val transitiveActive: List<CapabilityDefinition> = emptyList(),
        val generated: Int = 0,
        val entryByPin: Map<Pair<String, Int>, TypedEntry> = emptyMap(),
        val derivedSemantics: TypedSemanticProfile? = null,
        val derivedLevel: Int = 1,
    )

    fun teach(
        definition: CapabilityDefinition,
        cases: List<VerificationCase>,
        purpose: String?,
        semantics: TypedSemanticProfile? = null,
    ): LearningReceipt {
        if (!validIdentifier(definition.id) || definition.version < 1 || purpose != null && !validIdentifier(purpose) ||
            !validContract(definition.inputs, definition.output) || collectDependencies(definition.body).isNotEmpty()) {
            return invalid(definition.id, definition.version, "INVALID_X10_TEACHING_CONTRACT")
        }
        return registerVerified(definition, cases, provenance(teaching, purpose, semantics = semantics, level = 0), teaching)
    }

    fun ordinary(
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        goalSemantics: TypedSemanticProfile? = null,
    ): MetaCompositionResult {
        val inputs = argumentTypes(purpose, arguments, output) ?: return denied("INVALID_TYPED_GOAL")
        val revision = registry.lastEventSequence()
        val entries = registry.x10Activations(capacity + 1)
        if (entries.size > capacity) return denied("COMPOSITION_INVENTORY_BUDGET", "RESOURCE_LIMIT")
        val matches = entries.mapNotNull { (id, version) -> entry(id, version) }.filter { it.purpose == purpose }
        if (matches.isEmpty()) return executeSearch(purpose, arguments, inputs, output, null, revision, goalSemantics)

        val typeCompatible = matches.filter { it.definition.inputs == inputs && it.definition.output == output }
        if (typeCompatible.isEmpty()) return denied("INCOMPATIBLE_TYPED_GOAL")

        val semanticCompatible = if (goalSemantics != null && goalSemantics.isDeclared()) {
            typeCompatible.filter { matchesEntrySemantics(it.semantics, goalSemantics) }
        } else typeCompatible
        if (semanticCompatible.isEmpty()) return denied("SEMANTIC_CONTRACT_MISMATCH")

        // Goals with a recorded activation use an exact version. A revoked or broken pin is visible as a failure.
        val latest = semanticCompatible.groupBy { it.definition.id }.map { (_, versions) ->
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
        val entryMap = buildEntryMap(entries)
        return outcome(executed.result, executed.code, mode, planId, 0, calls, found.bridge, found.definition.body, entryMap, found.level)
    }

    fun manual(
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        first: DependencyPin,
        second: DependencyPin,
        goalSemantics: TypedSemanticProfile? = null,
    ): MetaCompositionResult {
        val inputs = argumentTypes(purpose, arguments, output) ?: return denied("INVALID_TYPED_GOAL")
        return executeSearch(purpose, arguments, inputs, output, first to second, registry.lastEventSequence(), goalSemantics)
    }

    fun persist(
        id: String,
        version: Int,
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        verificationInputs: List<Map<String, CapValue>>,
        goalSemantics: TypedSemanticProfile? = null,
    ): LearningReceipt {
        val inputs = argumentTypes(purpose, arguments, output)
        if (!validIdentifier(id) || version < 1 || inputs == null || verificationInputs.size !in 4..32 ||
            verificationInputs.toSet().size != verificationInputs.size ||
            verificationInputs.any { argumentTypes(purpose, it, output) != inputs }) {
            return invalid(id, version, "INVALID_COMPOSITION_VERIFICATION_INPUTS")
        }
        val revision = registry.lastEventSequence()
        val search = search(purpose, inputs, output, null, goalSemantics)
        val plan = search.candidate ?: return invalid(id, version, search.failure?.reason.orEmpty())
        val downstream = plan.body as Expr.Call
        val bridge = downstream.args.entries.single { it.value is Expr.Call }
        val upstream = bridge.value as Expr.Call
        // The witness evaluates the two active parent versions separately via executeActive (enforcing
        // transitive dependency health on C -> A, B). Zero access to C/E gold labels or evaluator.
        val cases = verificationInputs.mapIndexed { index, values ->
            val expected = independentlyCompose(upstream, downstream, values)
                ?: return invalid(id, version, "PARENT_EQUIVALENCE_UNAVAILABLE")
            VerificationCase("derived-" + (index + 1), values, EvalResult.Known(expected))
        }
        if (registry.lastEventSequence() != revision) return invalid(id, version, "CAPABILITY_STATE_CHANGED")
        val definition = CapabilityDefinition(id, version, inputs, output, downstream)
        val persistedSemantics = search.derivedSemantics ?: goalSemantics
        val publication = registerVerified(
            definition,
            cases,
            provenance(persistent, purpose, bridge.key, persistedSemantics, search.derivedLevel),
            persistent,
        )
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
        return registerVerified(
            definition,
            cases,
            provenance(teaching, previous.purpose, semantics = previous.semantics, level = 0),
            teaching,
        )
    }

    private fun executeSearch(
        purpose: String,
        arguments: Map<String, CapValue>,
        inputs: Map<String, CapType>,
        output: CapType,
        ordered: Pair<DependencyPin, DependencyPin>?,
        revision: Long,
        goalSemantics: TypedSemanticProfile?,
    ): MetaCompositionResult {
        val search = search(purpose, inputs, output, ordered, goalSemantics)
        val candidate = search.candidate ?: return requireNotNull(search.failure)
        val mode = if (ordered == null) "AUTONOMOUS" else "MANUAL_REFERENCE"
        val downstream = candidate.body as Expr.Call
        val childName = downstream.args.entries.single { it.value is Expr.Call }.key
        val calls = mutableListOf<CapabilityCallObservation>()
        // Resolver contains ONLY active capabilities whose full transitive dependency chain passed ActivationGate.
        val evaluator = CapabilityInterpreter(InMemoryResolver(search.transitiveActive))
        val result = evaluator.execute(
            CapabilityDefinition("__x10_ephemeral", 1, inputs, output, downstream),
            known(arguments), executionBudget, calls::add,
        )
        if (registry.lastEventSequence() != revision) return denied("CAPABILITY_STATE_CHANGED")
        return outcome(result, null, mode, candidate.astHash, search.generated, calls, childName, downstream, search.entryByPin, search.derivedLevel)
    }

    private fun search(
        purpose: String,
        inputs: Map<String, CapType>,
        output: CapType,
        ordered: Pair<DependencyPin, DependencyPin>?,
        goalSemantics: TypedSemanticProfile?,
    ): Search {
        val identities = registry.x10Activations(capacity + 1)
        if (identities.size > capacity) return Search(failure = denied("COMPOSITION_INVENTORY_BUDGET", "RESOURCE_LIMIT"))
        val entryMap = buildEntryMap(identities)

        // OA-FUSION-02 P3: both verified teaching leaves AND previously persisted composed capabilities (C=A+B)
        // are eligible parents, bounded by recursion level and excluding trivial self-purpose re-wrapping.
        val eligibleEntries = entryMap.values.filter { e ->
            (e.origin == teaching || (e.origin == persistent && e.purpose != purpose && e.level < maxRecursionLevel))
        }
        val active = registry.activeCapabilities(eligibleEntries.map { it.definition.id to it.definition.version })
        val activeKeys = active.map { it.id to it.version }.toSet()

        // Collect active transitive dependencies (e.g. A and B referenced inside persisted C) so B0 typecheck
        // and interpreter can execute nested calls while enforcing ActivationGate on every ancestor.
        val transitiveMap = LinkedHashMap<Pair<String, Int>, CapabilityDefinition>()
        for (def in active) transitiveMap[def.id to def.version] = def
        val queue = ArrayDeque(active)
        var hops = 0
        while (queue.isNotEmpty() && hops < capacity * 4) {
            hops++
            val current = queue.removeFirst()
            for (dep in collectDependencies(current.body)) {
                val key = dep.id to dep.version
                if (key in transitiveMap) continue
                val resolved = registry.activeCapabilities(listOf(key)).singleOrNull() ?: continue
                if (resolved.contentHash() != dep.contentHash) continue
                transitiveMap[key] = resolved
                queue.addLast(resolved)
            }
        }
        val transitiveActive = transitiveMap.values.toList()

        if (ordered != null) {
            val pins = active.map { DependencyPin(it.id, it.version, it.contentHash()) }.toSet()
            if (ordered.first !in pins || ordered.second !in pins) return Search(failure = denied("MANUAL_PARENT_NOT_ACTIVE"))
        }

        // Semantic compatibility filter preventing type-only collisions (e.g., Int64[kpa] vs Int64[celsius]).
        val hasGoalSemantics = goalSemantics != null && goalSemantics.isDeclared()
        val filter: ((CapabilityDefinition, CapabilityDefinition, String, Map<String, String>, Map<String, String>) -> Boolean) =
            { first, second, bridgeArg, firstBindings, secondBindings ->
                val e1 = entryMap[first.id to first.version]
                val e2 = entryMap[second.id to second.version]
                val s1 = e1?.semantics
                val s2 = e2?.semantics
                val bridgeOk = run {
                    val out1 = s1?.output
                    val in2 = s2?.inputs?.get(bridgeArg)
                    if (out1 != null && in2 != null && (out1.isDeclared() || in2.isDeclared())) {
                        out1.compatibleWith(in2, requireBothWhenEitherDeclared = true)
                    } else if ((out1?.isDeclared() == true) || (in2?.isDeclared() == true)) {
                        false
                    } else true
                }
                val inputsOk = if (!hasGoalSemantics) true else {
                    val reqInputs = goalSemantics.inputs
                    val okFirst = firstBindings.all { (paramName, goalArgName) ->
                        val goalSlot = reqInputs[goalArgName]
                        val paramSlot = s1?.inputs?.get(paramName)
                        when {
                            goalSlot == null || !goalSlot.isDeclared() -> true
                            paramSlot == null || !paramSlot.isDeclared() -> false
                            else -> paramSlot.compatibleWith(goalSlot, requireBothWhenEitherDeclared = true)
                        }
                    }
                    val okSecond = secondBindings.all { (paramName, goalArgName) ->
                        val goalSlot = reqInputs[goalArgName]
                        val paramSlot = s2?.inputs?.get(paramName)
                        when {
                            goalSlot == null || !goalSlot.isDeclared() -> true
                            paramSlot == null || !paramSlot.isDeclared() -> false
                            else -> paramSlot.compatibleWith(goalSlot, requireBothWhenEitherDeclared = true)
                        }
                    }
                    okFirst && okSecond
                }
                val outputOk = if (!hasGoalSemantics || !goalSemantics.output.isDeclared()) true else {
                    val out2 = s2?.output
                    out2 != null && out2.isDeclared() && out2.compatibleWith(goalSemantics.output, requireBothWhenEitherDeclared = true)
                }
                // Guard against exceeding maximum recursion level
                val levelOk = maxOf(e1?.level ?: 0, e2?.level ?: 0) + 1 <= maxRecursionLevel
                bridgeOk && inputsOk && outputOk && levelOk
            }

        val result = CapabilityComposer().pipelines(
            inputs = inputs,
            output = output,
            library = active.filter { (it.id to it.version) in activeKeys },
            orderedPins = ordered,
            resolverLibrary = transitiveActive,
            semanticFilter = filter,
        )
        return when {
            result.truncated -> Search(failure = denied("COMPOSITION_SEARCH_BUDGET", "RESOURCE_LIMIT").copy(generated = result.generated))
            result.plans.isEmpty() -> Search(failure = denied("NO_COMPOSITION", "UNRESOLVED").copy(generated = result.generated))
            result.plans.size != 1 -> Search(failure = denied("COMPETING_TYPED_COMPOSITIONS", "UNRESOLVED").copy(generated = result.generated))
            else -> {
                val chosen = result.plans.single()
                val downstream = chosen.body as Expr.Call
                val upstream = downstream.args.values.single { it is Expr.Call } as Expr.Call
                val e1 = entryMap[upstream.id to upstream.version]
                val e2 = entryMap[downstream.id to downstream.version]
                val derivedLevel = maxOf(e1?.level ?: 0, e2?.level ?: 0) + 1
                val derivedSemantics = deriveSemantics(upstream, downstream, e1?.semantics, e2?.semantics)
                Search(
                    candidate = chosen,
                    active = active,
                    transitiveActive = transitiveActive,
                    generated = result.generated,
                    entryByPin = entryMap,
                    derivedSemantics = derivedSemantics,
                    derivedLevel = derivedLevel,
                )
            }
        }
    }

    private fun deriveSemantics(
        upstream: Expr.Call,
        downstream: Expr.Call,
        s1: TypedSemanticProfile?,
        s2: TypedSemanticProfile?,
    ): TypedSemanticProfile? {
        if (s1 == null && s2 == null) return null
        val derivedInputs = linkedMapOf<String, SlotSemantics>()
        upstream.args.forEach { (param, expr) ->
            val argName = (expr as? Expr.Arg)?.name ?: return@forEach
            s1?.inputs?.get(param)?.let { derivedInputs[argName] = it }
        }
        downstream.args.forEach { (param, expr) ->
            val argName = (expr as? Expr.Arg)?.name ?: return@forEach
            s2?.inputs?.get(param)?.let { derivedInputs[argName] = it }
        }
        val derivedOutput = s2?.output ?: SlotSemantics()
        val profile = TypedSemanticProfile(derivedInputs, derivedOutput)
        return profile.takeIf { it.isDeclared() }
    }

    private fun matchesEntrySemantics(entrySem: TypedSemanticProfile?, goalSem: TypedSemanticProfile): Boolean {
        if (entrySem == null || !entrySem.isDeclared()) return false
        if (goalSem.output.isDeclared() && !entrySem.output.compatibleWith(goalSem.output, requireBothWhenEitherDeclared = true)) {
            return false
        }
        for ((name, reqSlot) in goalSem.inputs) {
            if (!reqSlot.isDeclared()) continue
            val actualSlot = entrySem.inputs[name] ?: return false
            if (!actualSlot.compatibleWith(reqSlot, requireBothWhenEitherDeclared = true)) return false
        }
        return true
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

    private fun registerVerified(
        definition: CapabilityDefinition,
        cases: List<VerificationCase>,
        provenance: String,
        source: String,
    ): LearningReceipt {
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

    private fun buildEntryMap(identities: List<Pair<String, Int>>): Map<Pair<String, Int>, TypedEntry> =
        identities.mapNotNull { (id, version) -> entry(id, version)?.let { (id to version) to it } }.toMap()

    private fun entry(id: String, version: Int): TypedEntry? {
        val raw = registry.readProvenance(id, version) ?: return null
        val data = Json.parseToJsonElement(raw) as? JsonObject ?: return null
        val origin = data["acquisition_method"]?.jsonPrimitive?.contentOrNull ?: return null
        if (data["x10_profile"]?.jsonPrimitive?.contentOrNull != "oa_x10_v1" || origin !in setOf(teaching, persistent)) return null
        val definition = registry.inspectSelf(id, version).definition ?: return null
        val semantics = parseSemantics(data["semantics"] as? JsonObject)
        val level = data["composition_level"]?.jsonPrimitive?.intOrNull ?: if (origin == persistent) 1 else 0
        return TypedEntry(
            definition = definition,
            purpose = data["purpose"]?.jsonPrimitive?.contentOrNull,
            origin = origin,
            bridge = data["bridge_argument"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            semantics = semantics,
            level = level,
        )
    }

    private fun parseSemantics(obj: JsonObject?): TypedSemanticProfile? {
        if (obj == null) return null
        val inputsObj = obj["inputs"] as? JsonObject
        val inputs = inputsObj?.mapValues { (_, elem) ->
            parseSlot(elem as? JsonObject)
        }.orEmpty()
        val output = parseSlot(obj["output"] as? JsonObject)
        val profile = TypedSemanticProfile(inputs, output)
        return profile.takeIf { it.isDeclared() }
    }

    private fun parseSlot(obj: JsonObject?): SlotSemantics {
        if (obj == null) return SlotSemantics()
        return SlotSemantics(
            role = obj["role"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            unit = obj["unit"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            scope = obj["scope"]?.jsonPrimitive?.contentOrNull ?: "general",
        )
    }

    private fun provenance(
        origin: String,
        purpose: String?,
        bridge: String? = null,
        semantics: TypedSemanticProfile? = null,
        level: Int = 0,
    ): String = buildJsonObject {
        put("x10_profile", "oa_x10_v1")
        put("acquisition_method", origin)
        if (purpose != null) put("purpose", purpose)
        if (bridge != null) put("bridge_argument", bridge)
        if (level > 0) put("composition_level", level)
        if (semantics != null && semantics.isDeclared()) {
            put("semantics", buildJsonObject {
                put("inputs", buildJsonObject {
                    semantics.inputs.toSortedMap().forEach { (k, v) ->
                        put(k, buildJsonObject {
                            if (v.role.isNotBlank()) put("role", v.role)
                            if (v.unit.isNotBlank()) put("unit", v.unit)
                            if (v.scope.isNotBlank() && v.scope != "general") put("scope", v.scope)
                        })
                    }
                })
                put("output", buildJsonObject {
                    if (semantics.output.role.isNotBlank()) put("role", semantics.output.role)
                    if (semantics.output.unit.isNotBlank()) put("unit", semantics.output.unit)
                    if (semantics.output.scope.isNotBlank() && semantics.output.scope != "general") put("scope", semantics.output.scope)
                })
            })
        }
    }.toString()

    private fun outcome(
        result: EvalResult?,
        reason: String?,
        mode: String,
        planId: String,
        generated: Int,
        calls: List<CapabilityCallObservation>,
        bridge: String,
        body: Expr,
        entryMap: Map<Pair<String, Int>, TypedEntry>,
        compositionDepth: Int,
    ): MetaCompositionResult {
        val directPins = collectDependencies(body).toSet()
        val parents = calls.mapNotNull { observation ->
            val value = (observation.result as? EvalResult.Known)?.value ?: return@mapNotNull null
            val inputs = observation.arguments.mapValues { (_, argument) ->
                (argument as? EvalResult.Known)?.value ?: return@mapNotNull null
            }
            val meta = entryMap[observation.pin.id to observation.pin.version]
            val depth = if (observation.pin in directPins) 1 else 2
            MetaParentUse(observation.pin, inputs, value, depth = depth, origin = meta?.origin.orEmpty())
        }
        if (result is EvalResult.Known && bridge.isNotEmpty()) {
            val topLevel = parents.filter { it.depth == 1 }
            // Verify direct top-level bridge consumption (e.g. C -> D in E, or A -> B in C).
            if (topLevel.size != 2 || topLevel[1].arguments[bridge] != topLevel[0].value) {
                return denied("COMPOSITION_CONSUMPTION_NOT_OBSERVED")
            }
            // If the upstream top-level parent is itself a persisted composition (e.g. C = A + B),
            // verify its nested parent consumption also actually occurred inside the interpreter!
            val upstreamMeta = entryMap[topLevel[0].pin.id to topLevel[0].pin.version]
            if (upstreamMeta?.origin == persistent && upstreamMeta.bridge.isNotEmpty()) {
                val nested = parents.filter { it.depth >= 2 }
                if (nested.size < 2 || nested[nested.size - 1].arguments[upstreamMeta.bridge] != nested[nested.size - 2].value) {
                    return denied("RECURSIVE_PARENT_CONSUMPTION_NOT_OBSERVED")
                }
            }
        }
        return when (result) {
            is EvalResult.Known -> MetaCompositionResult(
                "OK", result.value, "", mode, planId, generated, parents, bridge, compositionDepth,
            )
            is EvalResult.Unknown -> MetaCompositionResult(
                "UNRESOLVED", reason = result.reason, mode = mode,
                planId = planId, generated = generated, parents = parents, bridgedArgument = bridge,
                compositionDepth = compositionDepth,
            )
            is EvalResult.Error -> MetaCompositionResult(
                "REJECTED", reason = result.code, mode = mode,
                planId = planId, generated = generated, parents = parents, bridgedArgument = bridge,
                compositionDepth = compositionDepth,
            )
            null -> MetaCompositionResult(
                "REJECTED", reason = reason ?: "COMPOSITION_NOT_EXECUTED", mode = mode,
                planId = planId, generated = generated, compositionDepth = compositionDepth,
            )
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
