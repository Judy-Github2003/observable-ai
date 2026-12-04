// 修改：Gemini 4 Neon，2026-12-04，OA-FUSION-02：接入提交后生命周期事件发布与语义感知递归组合，保持单连接 SQLite 原子事务。
// 修改：Codex，2026-12-04，将 X10 类型组合挂到同一个能力注册表，保持普通默认路线。
// Codex, 2026-12-04. Route finite V2 induction through frozen B0 persistence, validation and execution gates.
package oa.fusion.kernel

import java.nio.file.Files
import java.nio.file.Path
import java.time.Instant
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.contentOrNull
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityActivationService
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityExecutionService
import logic.capability.CapabilityRevocationService
import logic.capability.CapabilityVerificationService
import logic.capability.DependencyPin
import logic.capability.EvalBudget
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.SqliteCapabilityRegistry
import logic.capability.TrustedSuiteRegistry
import logic.capability.TrustedVerificationSuite
import logic.capability.VerificationCase
import logic.capability.VerificationSource
import logic.capability.sha256
import logic.discovery.ConsistencyEngine
import logic.discovery.HypothesisGenerator
import logic.discovery.LearningState
import logic.discovery.Observation
import logic.discovery.QueryPlanner
import logic.discovery.userText
import oa.fusion.contract.CapabilityLifecycleEvent
import oa.fusion.contract.CapabilityLifecycleKind
import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.contract.CapabilityPinRef

data class LearningExample(val id: String, val fields: Map<String, String>, val expected: Boolean)

data class DiscoverableRule(val id: String, val version: Int, val contentHash: String,
                            val schema: Map<String, List<String>>, val origin: String)

data class RuleInventory(val revision: Long, val candidates: List<DiscoverableRule>, val truncated: Boolean)

data class LearningReceipt(
    val status: String,
    val id: String,
    val version: Int,
    val contentHash: String = "",
    val reason: String = "",
    val generated: Int = 0,
    val surviving: Int = 0,
    val equivalenceClasses: Int = 0,
    val verified: Int = 0,
    val verificationCount: Int = 0,
    val verificationRunId: String = "",
    val activationId: String = "",
    val evidenceHash: String = "",
    val rule: String = "",
    val suggestion: Map<String, String> = emptyMap(),
    val source: String = "",
)

data class CapabilityEvent(val sequence: Long, val kind: String, val capabilityId: String, val version: Int, val payload: String)

data class LearningExercise(
    val proposed: LearningReceipt,
    val activated: LearningReceipt,
    val consumed: FormalResult,
    val revoked: LearningReceipt,
    val rejectedAfterRevocation: FormalResult,
    val restored: LearningReceipt,
    val consumedAfterRestore: FormalResult,
    val events: List<CapabilityEvent>,
)

/**
 * The host gives a new state file. The imported registry checks the OA application ID
 * before any writes to an existing file. One owner serializes transition and reads.
 */
class LearnedKernel(
    dbPath: Path,
    private val lifecyclePublisher: CapabilityLifecyclePublisher = CapabilityLifecyclePublisher.NOOP,
) : AutoCloseable {
    private val registry: SqliteCapabilityRegistry
    private val metaComposition: MetaComposition

    init {
        val path = dbPath.toAbsolutePath().normalize()
        Files.createDirectories(path.parent)
        registry = SqliteCapabilityRegistry(path, fusionState = true)
        metaComposition = MetaComposition(registry)
    }

    private fun emitPostCommit(kind: CapabilityLifecycleKind, receipt: LearningReceipt, reason: String = receipt.reason) {
        val seq = registry.lastEventSequence()
        val pins = registry.recordedDependencies(receipt.id, receipt.version)
            .map { CapabilityPinRef(it.id, it.version, it.contentHash) }
        val eventId = "cap-ev-$seq-${kind.name.lowercase()}-${receipt.id}-v${receipt.version}"
        lifecyclePublisher.publish(
            CapabilityLifecycleEvent(
                eventId = eventId,
                sqliteSequence = seq,
                kind = kind,
                capabilityId = receipt.id,
                version = receipt.version,
                contentHash = receipt.contentHash,
                reason = reason.ifBlank { kind.name.lowercase() },
                committedAt = Instant.now().toString(),
                parentPins = pins,
                stateRevision = seq,
            ),
        )
    }

    @Synchronized
    fun lastEventSequence(): Long = registry.lastEventSequence()

    @Synchronized
    fun readDependencies(id: String, version: Int): List<CapabilityPinRef> =
        registry.recordedDependencies(id, version).map { CapabilityPinRef(it.id, it.version, it.contentHash) }

    @Synchronized
    fun teachTyped(
        definition: CapabilityDefinition,
        cases: List<VerificationCase>,
        purpose: String? = null,
        semantics: TypedSemanticProfile? = null,
    ): LearningReceipt {
        val receipt = metaComposition.teach(definition, cases, purpose, semantics)
        if (receipt.status == "ACTIVE") emitPostCommit(CapabilityLifecycleKind.ACTIVATED, receipt, "x10_typed_teaching")
        return receipt
    }

    @Synchronized
    fun composeGoal(
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        goalSemantics: TypedSemanticProfile? = null,
    ): MetaCompositionResult =
        metaComposition.ordinary(purpose, arguments, output, goalSemantics)

    @Synchronized
    fun executeManualComposition(
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        first: DependencyPin,
        second: DependencyPin,
        goalSemantics: TypedSemanticProfile? = null,
    ): MetaCompositionResult =
        metaComposition.manual(purpose, arguments, output, first, second, goalSemantics)

    @Synchronized
    fun persistComposition(
        id: String,
        version: Int,
        purpose: String,
        arguments: Map<String, CapValue>,
        output: CapType,
        verificationInputs: List<Map<String, CapValue>>,
        goalSemantics: TypedSemanticProfile? = null,
    ): LearningReceipt {
        val receipt = metaComposition.persist(id, version, purpose, arguments, output, verificationInputs, goalSemantics)
        if (receipt.status == "ACTIVE") emitPostCommit(CapabilityLifecycleKind.ACTIVATED, receipt, "x10_typed_persisted")
        return receipt
    }

    @Synchronized
    fun restoreTyped(id: String, fromVersion: Int, toVersion: Int, cases: List<VerificationCase>): LearningReceipt {
        val receipt = metaComposition.restore(id, fromVersion, toVersion, cases)
        if (receipt.status == "ACTIVE") emitPostCommit(CapabilityLifecycleKind.RESTORED, receipt, "restored_from_v$fromVersion")
        return receipt
    }

    @Synchronized
    fun propose(
        id: String,
        version: Int,
        schema: Map<String, List<String>>,
        observations: List<LearningExample>,
        maxHypotheses: Int = 256,
        purpose: String? = null,
        activeQuery: Boolean = true,
        historical: Boolean = false,
    ): LearningReceipt {
        if (!name.matches(id) || version < 1) return failed(id, version, "invalid_identity")
        if (purpose != null && !name.matches(purpose)) return failed(id, version, "invalid_purpose")
        if (schema.isEmpty() || schema.size > 8 || maxHypotheses !in 1..256) return failed(id, version, "invalid_learning_budget")
        val ordered = linkedMapOf<String, List<String>>()
        var assignments = 1
        var count = 0
        var priorValues = 0
        for ((field, supplied) in schema.toSortedMap()) {
            if (!name.matches(field) || supplied.isEmpty() || supplied.size > 16 || supplied.toSet().size != supplied.size ||
                supplied.any { !validFeature(it) }
            ) return failed(id, version, "invalid_schema")
            assignments *= supplied.size
            count += supplied.size + priorValues * supplied.size
            priorValues += supplied.size
            if (assignments > 256 || count > maxHypotheses) return failed(id, version, "hypothesis_budget", "RESOURCE_LIMIT")
            ordered[field] = supplied.sorted()
        }
        val problem = exampleProblem(ordered, observations)
        if (problem != null) return failed(id, version, problem)
        if (historical) {
            val selection = HistoricalLearning.select(ordered, observations, maxHypotheses)
            val receipt = LearningReceipt("UNKNOWN", id, version, reason = selection.reason,
                generated = selection.generated, surviving = selection.surviving, evidenceHash = evidenceHash(observations),
                rule = selection.canonical, suggestion = if (activeQuery) selection.suggestion else emptyMap(),
                source = "fusion_finite_b0_predicate_selection")
            val program = selection.expression ?: return receipt
            return registerProgram(program, ordered, observations, receipt, purpose)
        }

        val objects = linkedMapOf<String, LinkedHashMap<String, String>>()
        val labels = observations.map { item ->
            objects[item.id] = LinkedHashMap(item.fields)
            Observation(item.id, item.expected, item.id, "fixture_or_user_observation", "sealed-batch")
        }
        val hypotheses = HypothesisGenerator.generate(ordered)
        val surviving = hypotheses.filter { ConsistencyEngine.consistent(it, labels, objects) }
        val groups = ConsistencyEngine.equivalenceClasses(surviving, ordered)
        val evidenceHash = evidenceHash(observations)
        val initial = LearningReceipt(
            "UNKNOWN", id, version, generated = hypotheses.size, surviving = surviving.size,
            equivalenceClasses = groups.size, evidenceHash = evidenceHash, source = "historical_v2_finite_induction",
        )
        if (groups.isEmpty()) return initial.copy(reason = "no_consistent_hypothesis")
        if (groups.size > 1) {
            val observedHashes = observations.map { assignmentHash(it.fields) }.toSet()
            val queryPool = ConsistencyEngine.domainAssignments(ordered)
                .filter { assignmentHash(it) !in observedHashes }
                .mapIndexed { index, fields -> "q-" + index.toString().padStart(3, '0') to LinkedHashMap(fields) }
                .toMap(LinkedHashMap())
            val state = LearningState(
                "bounded-learning", ordered, queryPool, queryPool.keys.toList(),
                mutableListOf(), mutableListOf(), null, null,
            )
            val choice = if (activeQuery) QueryPlanner.choose(groups.map { it.first() }, state) else null
            return initial.copy(reason = "ambiguous_hypotheses", suggestion = choice?.features.orEmpty())
        }
        val winner = groups.single().first()
        val clauses: List<Expr> = winner.clauses.map {
            Expr.Eq(Expr.Arg(it.field, CapType.Str), Expr.Const(CapValue.Str(it.eq)))
        }
        val body = clauses.reduce { left, right -> Expr.And(left, right) }
        return registerProgram(body, ordered, observations, initial.copy(rule = winner.userText()), purpose)
    }

    private fun registerProgram(body: Expr, schema: Map<String, List<String>>, observations: List<LearningExample>,
                                initial: LearningReceipt, purpose: String?): LearningReceipt {
        val definition = CapabilityDefinition(initial.id, initial.version, schema.mapValues { CapType.Str }, CapType.Bool3, body)
        val provenance = buildJsonObject {
            put("acquisition_method", initial.source)
            put("evidence_sha256", initial.evidenceHash)
            put("training_assignments", JsonArray(observations.map { JsonPrimitive(assignmentHash(it.fields)) }))
            put("schema", JsonObject(schema.mapValues { (_, values) -> JsonArray(values.map(::JsonPrimitive)) }))
            put("rule", initial.rule)
            put("bounded_hypotheses", initial.generated)
            if (purpose != null) put("purpose", purpose)
        }.toString()
        val registered = registry.propose(definition, provenance)
        if (!registered.ok) return initial.copy(status = "REJECTED", reason = registered.code ?: "proposal_failed")
        // Repeated proposals agree on both executable content and immutable outcome evidence.
        if (registry.readProvenance(initial.id, initial.version) != provenance) {
            return initial.copy(status = "REJECTED", reason = "proposal_provenance_conflict")
        }
        return initial.copy(status = "PROPOSED", reason = "", contentHash = definition.contentHash())
    }

    @Synchronized
    fun verifyAndActivate(id: String, version: Int, holdout: List<LearningExample>): LearningReceipt {
        val found = registry.inspect(id, version)
        val hash = found.contentHash ?: return failed(id, version, found.code ?: "not_found")
        val provenance = readProvenance(id, version) ?: return failed(id, version, "missing_training_provenance")
        val problem = exampleProblem(provenance.schema, holdout)
        if (problem != null) return failed(id, version, problem)
        if (holdout.any { assignmentHash(it.fields) in provenance.training }) return failed(id, version, "holdout_training_overlap")

        val testHash = evidenceHash(holdout)
        val suite = TrustedVerificationSuite.create("oa-holdout-" + testHash.take(32), 1, holdout.map { item ->
            VerificationCase(item.id, item.fields.mapValues { CapValue.Str(it.value) }, EvalResult.Known(CapValue.Bool(item.expected)))
        })
        val suites = TrustedSuiteRegistry()
        // Host-supplied cases bypass the learner. This API cannot certify examiner independence.
        suites.register(suite, VerificationSource.IMPLEMENTER_RUN)
        val run = CapabilityVerificationService(registry, suites).verify(id, version, suite.suiteId, suite.suiteVersion)
        val result = LearningReceipt(
            "REJECTED", id, version, hash, run.code ?: run.outcome.code.orEmpty(), verified = run.outcome.passedCount,
            verificationCount = run.outcome.caseCount, verificationRunId = run.runId.orEmpty(),
            evidenceHash = testHash, rule = provenance.rule, source = provenance.source,
        )
        if (!run.recorded || !run.outcome.ok || run.runId == null) return result
        val active = CapabilityActivationService(registry, suites).activate(id, version, run.runId)
        return if (active.ok) {
            val activated = result.copy(status = "ACTIVE", reason = "", activationId = active.activationId.orEmpty())
            emitPostCommit(CapabilityLifecycleKind.ACTIVATED, activated, "verified_activation")
            activated
        } else result.copy(reason = active.code ?: "activation_failed")
    }

    @Synchronized
    fun call(
        id: String,
        version: Int,
        fields: Map<String, String>,
        expectedHash: String? = null,
    ): FormalResult {
        val inspected = registry.inspect(id, version)
        val definition = inspected.definition ?: return FormalResult("REJECTED", reason = inspected.code ?: "not_found")
        val hash = inspected.contentHash.orEmpty()
        if (expectedHash != null && expectedHash != hash) return FormalResult("REJECTED", reason = "capability_pin_mismatch")
        if (!definition.inputs.keys.containsAll(fields.keys) || fields.values.any { !validFeature(it) }) {
            return FormalResult("REJECTED", reason = "invalid_features")
        }
        val values = definition.inputs.keys.associateWith { key ->
            fields[key]?.let { EvalResult.Known(CapValue.Str(it)) } ?: EvalResult.Unknown("missing_feature")
        }
        val execution = CapabilityExecutionService(registry).executeActive(id, version, values, EvalBudget(512))
        val result = execution.result ?: return FormalResult("REJECTED", reason = execution.code ?: "capability_denied", mechanisms = registryOnly)
        return FormalKernel.wire(result, registryOnly + setOf("B0-IR", "B0-INTERPRET")).copy(capabilityHash = hash)
    }

    @Synchronized
    fun revoke(id: String, version: Int, reason: String, evidence: String): LearningReceipt {
        val hash = registry.inspect(id, version).contentHash.orEmpty()
        val state = CapabilityRevocationService(registry).revoke(id, version, reason, evidence)
        return if (state.ok) {
            val receipt = LearningReceipt("REVOKED", id, version, hash, evidenceHash = evidence)
            emitPostCommit(CapabilityLifecycleKind.REVOKED, receipt, reason)
            receipt
        } else failed(id, version, state.code ?: "revoke_failed")
    }

    @Synchronized
    fun restore(id: String, fromVersion: Int, toVersion: Int, holdout: List<LearningExample>): LearningReceipt {
        if (toVersion <= fromVersion) return failed(id, toVersion, "restoration_requires_newer_version")
        if (registry.readRevocation(id, fromVersion) == null) return failed(id, toVersion, "source_not_revoked")
        val prior = registry.inspect(id, fromVersion).definition ?: return failed(id, toVersion, "source_not_readable")
        val provenance = registry.readProvenance(id, fromVersion) ?: return failed(id, toVersion, "missing_training_provenance")
        val restored = registry.propose(prior.copy(version = toVersion), provenance)
        if (!restored.ok) return failed(id, toVersion, restored.code ?: "restore_proposal_failed")
        if (registry.readProvenance(id, toVersion) != provenance) return failed(id, toVersion, "proposal_provenance_conflict")
        val receipt = verifyAndActivateInternal(id, toVersion, holdout, CapabilityLifecycleKind.RESTORED, "restored_from_v$fromVersion")
        return receipt
    }

    private fun verifyAndActivateInternal(
        id: String,
        version: Int,
        holdout: List<LearningExample>,
        eventKind: CapabilityLifecycleKind,
        eventReason: String,
    ): LearningReceipt {
        val found = registry.inspect(id, version)
        val hash = found.contentHash ?: return failed(id, version, found.code ?: "not_found")
        val provenance = readProvenance(id, version) ?: return failed(id, version, "missing_training_provenance")
        val problem = exampleProblem(provenance.schema, holdout)
        if (problem != null) return failed(id, version, problem)
        if (holdout.any { assignmentHash(it.fields) in provenance.training }) return failed(id, version, "holdout_training_overlap")

        val testHash = evidenceHash(holdout)
        val suite = TrustedVerificationSuite.create("oa-holdout-" + testHash.take(32), 1, holdout.map { item ->
            VerificationCase(item.id, item.fields.mapValues { CapValue.Str(it.value) }, EvalResult.Known(CapValue.Bool(item.expected)))
        })
        val suites = TrustedSuiteRegistry()
        suites.register(suite, VerificationSource.IMPLEMENTER_RUN)
        val run = CapabilityVerificationService(registry, suites).verify(id, version, suite.suiteId, suite.suiteVersion)
        val result = LearningReceipt(
            "REJECTED", id, version, hash, run.code ?: run.outcome.code.orEmpty(), verified = run.outcome.passedCount,
            verificationCount = run.outcome.caseCount, verificationRunId = run.runId.orEmpty(),
            evidenceHash = testHash, rule = provenance.rule, source = provenance.source,
        )
        if (!run.recorded || !run.outcome.ok || run.runId == null) return result
        val active = CapabilityActivationService(registry, suites).activate(id, version, run.runId)
        return if (active.ok) {
            val activated = result.copy(status = "ACTIVE", reason = "", activationId = active.activationId.orEmpty())
            emitPostCommit(eventKind, activated, eventReason)
            activated
        } else result.copy(reason = active.code ?: "activation_failed")
    }

    /** Development replay; independent panels must supply their own observations and held-out inputs. */
    @Synchronized
    fun boundedLearningExercise(id: String = "bounded-rule", version: Int = 1, purpose: String? = null): LearningExercise {
        val schema = linkedMapOf("source" to listOf("hot", "cold"), "state" to listOf("valid", "invalid"),
            "generation" to listOf("training", "holdout"))
        fun cases(generation: String): List<LearningExample> = schema.getValue("source").flatMap { source ->
            schema.getValue("state").map { state ->
                val fields = mapOf("source" to source, "state" to state, "generation" to generation)
                LearningExample(listOf(generation, source, state).joinToString("-"), fields, source == "hot" && state == "valid")
            }
        }
        val cursor = registry.lastEventSequence()
        val train = cases("training")
        val holdout = cases("holdout")
        val proposal = propose(id, version, schema, train, purpose = purpose)
        val notRun = LearningReceipt("NOT_RUN", id, version)
        val noResult = FormalResult("NOT_RUN")
        if (proposal.status != "PROPOSED") return LearningExercise(
            proposal, notRun, noResult, notRun, noResult, notRun, noResult, outbox(cursor),
        )
        val activated = verifyAndActivate(id, version, holdout)
        if (activated.status != "ACTIVE") return LearningExercise(
            proposal, activated, noResult, notRun, noResult, notRun, noResult, outbox(cursor),
        )
        val positive = holdout.single { it.expected }.fields
        val consumed = call(id, version, positive, activated.contentHash)
        val revoked = revoke(id, version, "development_revoke", proposal.evidenceHash)
        val rejected = call(id, version, positive, activated.contentHash)
        val restored = restore(id, version, version + 1, holdout)
        val recovered = call(id, version + 1, positive, restored.contentHash)
        return LearningExercise(proposal, activated, consumed, revoked, rejected, restored, recovered, outbox(cursor))
    }

    @Synchronized
    fun outbox(afterSequence: Long = 0, limit: Int = 256): List<CapabilityEvent> {
        require(afterSequence >= 0 && limit in 1..1024)
        return registry.outboxAfter(afterSequence, limit).map { CapabilityEvent(it.sequence, it.kind, it.id, it.version, it.payload) }
    }

    data class CapabilitySnapshot(val outboxSequence: Long, val active: Map<Pair<String, Int>, String>)

    @Synchronized
    fun snapshot(): CapabilitySnapshot {
        val (sequence, active) = registry.fusionSnapshot()
        return CapabilitySnapshot(sequence, active)
    }

    /** Codex, 2026-12-04. Discover only versioned, active, typed programs in this capability store. */
    @Synchronized
    fun discover(purpose: String, budget: Int = 64): RuleInventory {
        require(name.matches(purpose) && budget in 1..64)
        val (revision, active) = registry.fusionSnapshot()
        if (active.size > budget) return RuleInventory(revision, emptyList(), true)
        val candidates = active.mapNotNull { (key, hash) ->
            val (id, version) = key
            val provenance = readProvenance(id, version) ?: return@mapNotNull null
            if (provenance.purpose != purpose) return@mapNotNull null
            DiscoverableRule(id, version, hash, provenance.schema, provenance.source)
        }.sortedWith(compareBy<DiscoverableRule> { it.id }.thenByDescending { it.version })
        return RuleInventory(revision, candidates, false)
    }

    /**
     * Codex, 2026-12-04. A shared structure may execute only after ordinary discovery selected one exact pin.
     * Auxiliary programs supply structure, leaving goal selection and the chosen rule's declared scope intact.
     */
    @Synchronized
    fun tryStructural(candidate: DiscoverableRule, fields: Map<String, String>): StructuralUse? {
        val (_, active) = registry.fusionSnapshot()
        if (active.size > 64 || active[candidate.id to candidate.version] != candidate.contentHash) return null
        val selected = readProvenance(candidate.id, candidate.version) ?: return null
        if (selected.schema != candidate.schema || fields.keys != selected.schema.keys ||
            fields.any { (name, value) -> value !in selected.schema.getValue(name) }
        ) return null
        val peers = active.entries.asSequence()
            .filter { (key, hash) -> key.first != candidate.id && hash != candidate.contentHash }
            .sortedWith(compareBy({ it.key.first }, { it.key.second }))
            .mapNotNull { (key, hash) ->
                val (id, version) = key
                val provenance = readProvenance(id, version) ?: return@mapNotNull null
                if (provenance.schema.keys != selected.schema.keys) return@mapNotNull null
                DiscoverableRule(id, version, hash, provenance.schema, provenance.source)
            }.take(8)
        for (peer in peers) {
            val structure = HistoricalStructuralLearning.use(registry, listOf(candidate, peer), candidate, fields)
            if (structure.status == "KNOWN" && structure.value != null) return structure
        }
        return null
    }

    @Synchronized
    fun issueExecutionEvidence(candidate: DiscoverableRule, fields: Map<String, String>): ExecutedEvidence? =
        HistoricalExecutionEvidence.issue(registry, candidate, fields)

    @Synchronized
    override fun close() = registry.close()

    private data class Provenance(
        val schema: Map<String, List<String>>,
        val training: Set<String>,
        val source: String,
        val rule: String,
        val purpose: String?,
    )

    private fun readProvenance(id: String, version: Int): Provenance? {
        val raw = registry.readProvenance(id, version) ?: return null
        return runCatching {
            val parsed = Json.parseToJsonElement(raw).jsonObject
            Provenance(
                parsed.getValue("schema").jsonObject.mapValues { (_, values) -> values.jsonArray.map { it.jsonPrimitive.content } },
                parsed.getValue("training_assignments").jsonArray.map { it.jsonPrimitive.content }.toSet(),
                parsed.getValue("acquisition_method").jsonPrimitive.content, parsed.getValue("rule").jsonPrimitive.content,
                parsed["purpose"]?.jsonPrimitive?.contentOrNull,
            )
        }.getOrNull()
    }

    companion object {
        private val registryOnly = setOf("B0-REG")
        private val name = Regex("[A-Za-z][A-Za-z0-9_-]{0,31}")

        private fun failed(id: String, version: Int, reason: String, status: String = "REJECTED") =
            LearningReceipt(status, id, version, reason = reason)

        private fun exampleProblem(schema: Map<String, List<String>>, examples: List<LearningExample>): String? {
            if (examples.isEmpty() || examples.size > 128) return "invalid_example_count"
            if (examples.any { !name.matches(it.id) || it.fields.keys != schema.keys ||
                    it.fields.any { (field, value) -> value !in schema.getValue(field) }
                }
            ) return "invalid_examples"
            if (examples.map { it.id }.distinct().size != examples.size) return "duplicate_example_id"
            if (examples.map { assignmentHash(it.fields) }.distinct().size != examples.size) return "duplicate_assignment"
            return null
        }

        private fun validFeature(value: String): Boolean = value.isNotEmpty() && value.length <= 32

        private fun assignmentHash(fields: Map<String, String>): String =
            sha256(JsonObject(fields.toSortedMap().mapValues { JsonPrimitive(it.value) }).toString())

        private fun evidenceHash(rows: List<LearningExample>): String = sha256(rows.joinToString("\n") {
            listOf(it.id, assignmentHash(it.fields), it.expected.toString()).joinToString("\t")
        })
    }
}

