// Codex, 2026-12-04. Connect the existing typed registry and research policy to ordinary requests.
// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P1/P2/P3: propagate semantic profiles, multi-level parent FDA traces,
// and post-commit lifecycle publishers across ordinary and administrative capability flows.
package oa.fusion.runtime

import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityJson
import logic.capability.DependencyPin
import logic.capability.EvalResult
import logic.capability.VerificationCase
import logic.e3.dmrv.DmrvAction
import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.LearningReceipt
import oa.fusion.kernel.MetaCompositionResult
import oa.fusion.kernel.SlotSemantics
import oa.fusion.kernel.TypedSemanticProfile
import oa.fusion.kernel.X09Mode
import oa.fusion.kernel.X09StrategySession
import oa.fusion.runtime.internal.GoalSyntaxParser
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption.CREATE_NEW
import java.nio.file.StandardOpenOption.WRITE

internal val policyOptions = setOf("--policy-state", "--policy-mode", "--policy-fixed", "--policy-seed", "--policy-training-ids")
internal val researchRequestId = Regex("[A-Za-z0-9_.-]{1,100}")
private val atom = Regex("[A-Za-z0-9_.+-]{1,64}")
private val pinHash = Regex("[a-f0-9]{64}")
private val composition = Regex("compose\\s+([A-Za-z][A-Za-z0-9_-]{0,31})\\(([^()]*)\\)\\s*->\\s*(Int64|String|Bool3)", RegexOption.IGNORE_CASE)

internal data class CompositionGoal(val purpose: String, val args: Map<String, CapValue>, val output: CapType)

private fun capType(text: String): CapType? = when (text.lowercase()) {
    "int64" -> CapType.Int64
    "string" -> CapType.Str
    "bool3" -> CapType.Bool3
    else -> null
}

private fun capValue(text: String): CapValue? {
    val raw = text.substringAfter(':', "")
    return when (text.substringBefore(':')) {
        "i64" -> raw.toLongOrNull()?.let(CapValue::I64)
        "str" -> raw.takeIf(atom::matches)?.let(CapValue::Str)
        "bool" -> raw.toBooleanStrictOrNull()?.let(CapValue::Bool)
        else -> null
    }
}

private fun capArgs(text: String): Map<String, CapValue>? {
    if (text.isBlank()) return emptyMap()
    val fields = text.split(',')
    if (fields.size > 8) return null
    return buildMap {
        for (field in fields) {
            val key = field.substringBefore('=').trim()
            val value = capValue(field.substringAfter('=', "").trim())
            if (!identifier.matches(key) || key in this || value == null) return null
            put(key, value)
        }
    }
}

private fun capSchema(text: String): Map<String, CapType> = buildMap {
    val fields = text.split(',')
    require(fields.size in 1..8) { "CAPABILITY_SCHEMA_SIZE" }
    for (row in fields) {
        val key = row.substringBefore('=').trim()
        val type = capType(row.substringAfter('=', "").trim())
        require(identifier.matches(key) && key !in this && type != null) { "CAPABILITY_SCHEMA_FIELD" }
        put(key, type)
    }
}

private fun capText(value: CapValue): String = when (value) {
    is CapValue.I64 -> value.value.toString()
    is CapValue.Bool -> value.value.toString()
    is CapValue.Str -> value.value
    is CapValue.Rec -> value.fields.toSortedMap().entries.joinToString(",", "{", "}") { it.key + "=" + capText(it.value) }
}

internal fun parseComposition(text: String): CompositionGoal? {
    val match = composition.matchEntire(text.trim()) ?: return null
    return CompositionGoal(match.groupValues[1], capArgs(match.groupValues[2]) ?: return null, capType(match.groupValues[3]) ?: return null)
}

private fun recordComposition(result: MetaCompositionResult, trace: ExecutionTrace, requestId: String): RunResult {
    val mode = "mode=" + result.mode + "|generated=" + result.generated + "|depth=" + result.compositionDepth + "|plan=" + result.planId
    if (result.status != "OK" || result.value == null) {
        trace.emit("B0-COMBINE", if (result.status == "REJECTED") "REJECTED" else "NO_RESULT",
            listOf(requestId), reason = mode + "|" + result.reason)
        return RunResult(result.status, reason = result.reason)
    }
    if (result.mode == "TAUGHT") {
        val value = capText(requireNotNull(result.value))
        val answer = artifactId("meta-direct-result", result.planId, value)
        trace.emit("B0-COMBINE", "NO_RESULT", listOf(requestId), reason = "DIRECT_TYPED_CAPABILITY")
        trace.emit("B0-INTERPRET", "PRODUCED", listOf(requestId), answer, mode)
        return RunResult("OK", value, evidence = listOf(answer))
    }
    // Each receipt is returned by the actual pinned parent interpreter. Multi-level recursive parents
    // (e.g. A, B at depth=2 inside C at depth=1 feeding D at depth=1) all emit real producer->consumer edges.
    val plan = artifactId("composition-plan", result.planId, result.mode)
    trace.emit("B0-COMBINE", "PRODUCED", listOf(requestId), plan, mode + "|bridge=" + result.bridgedArgument)
    var prior = requestId
    val used = mutableListOf<String>()
    for (parent in result.parents) {
        val pin = parent.pin
        val reference = artifactId("meta-parent-pin", pin.id, pin.version.toString(), pin.contentHash, parent.depth.toString())
        val record = "id=" + pin.id + "|version=" + pin.version + "|depth=" + parent.depth + "|origin=" + parent.origin + "|sha256=" + pin.contentHash
        trace.emit("CAPABILITY-SNAPSHOT", "PRODUCED", listOf(plan), reference, record, version = pin.version.toString())
        val output = artifactId("meta-parent-result", reference, parent.arguments.toSortedMap().toString(), parent.value.toString())
        trace.emit("B0-INTERPRET", "CONSUMED", listOf(reference, plan, prior), reason = record, version = pin.version.toString())
        trace.emit("B0-INTERPRET", "PRODUCED", listOf(reference, plan, prior), output, record, version = pin.version.toString())
        used.add(output)
        prior = output
    }
    val value = capText(requireNotNull(result.value))
    val answer = artifactId("meta-result", plan, value)
    trace.emit("B0-COMBINE", "CONSUMED", listOf(plan) + used, reason = mode)
    trace.emit("B0-COMBINE", "PRODUCED", listOf(plan) + used, answer, mode)
    return RunResult("OK", value, evidence = listOf(answer))
}

internal fun resolveComposition(
    text: String,
    learner: LearnedKernel?,
    disabled: Set<String>,
    input: String,
    trace: ExecutionTrace,
    goalSemantics: TypedSemanticProfile? = null,
): RunResult {
    val goal = parseComposition(text) ?: return RunResult("REJECTED", reason = "COMPOSITION_GOAL_SYNTAX_OR_TYPE")
    val registry = learner ?: return RunResult("UNRESOLVED", reason = "LEARNING_STORE_UNAVAILABLE")
    if (disabled.any { it in setOf("B0-COMBINE", "B0-REG", "CAPABILITY-SEARCH", "ES-FORMAL") }) {
        return RunResult("UNRESOLVED", reason = "COMPOSITION_DISABLED")
    }
    val result = registry.composeGoal(goal.purpose, goal.args, goal.output, goalSemantics)
    // The direct-teaching control reaches the same typed request endpoint through the existing purpose registry.
    if (result.reason == "NO_COMPOSITION" && goal.output == CapType.Bool3 && goalSemantics == null) {
        val direct = registry.discover(goal.purpose)
        if (direct.truncated) return RunResult("RESOURCE_LIMIT", reason = "CAPABILITY_INVENTORY_BUDGET")
        if (direct.candidates.isNotEmpty()) {
            fun matchesDomain(value: CapValue, domain: Collection<String>): Boolean = when {
                domain.isEmpty() -> false
                domain.all { it == "true" || it == "false" } -> value is CapValue.Bool
                domain.all { it.toLongOrNull() != null } -> value is CapValue.I64
                else -> value is CapValue.Str
            }
            if (!direct.candidates.all { candidate ->
                    goal.args.keys == candidate.schema.keys && goal.args.all { (field, value) ->
                        matchesDomain(value, candidate.schema.getValue(field))
                    }
                }) {
                trace.emit("PLAN-BIND", "REJECTED", listOf(input), reason = "INCOMPATIBLE_TYPED_GOAL")
                return RunResult("REJECTED", reason = "INCOMPATIBLE_TYPED_GOAL")
            }
            val legacy = goal.args.mapValues { capText(it.value) }
            if (legacy.values.all { it.length <= 32 && atom.matches(it) }) {
                trace.emit("B0-COMBINE", "NO_RESULT", listOf(input), reason = "DIRECT_TEACHING_CONTROL")
                return resolveGoal(PredicateGoal(goal.purpose, legacy), false, registry, disabled, input, trace)
            }
        }
    }
    return recordComposition(result, trace, input)
}

internal fun policySession(opts: Map<String, String>): X09StrategySession? {
    if (opts.keys.none { it in policyOptions }) return null
    val file = Path.of(requireNotNull(opts["--policy-state"]) { "POLICY_STATE_REQUIRED" })
    val mode = X09Mode.valueOf(opts["--policy-mode"] ?: "FIXED")
    val action = DmrvAction.valueOf(opts["--policy-fixed"] ?: "ADD_BINARY")
    val seed = (opts["--policy-seed"] ?: "1").toLong()
    val training = opts["--policy-training-ids"]?.let { p ->
        val path = Path.of(p).toRealPath()
        require(Files.size(path) <= 65_536) { "POLICY_TRAINING_ID_FILE_BUDGET" }
        val ids = Files.readAllLines(path, UTF_8).filter(String::isNotBlank)
        require(ids.size <= 512 && ids.all(researchRequestId::matches) && ids.toSet().size == ids.size) { "POLICY_TRAINING_ID_CONTRACT" }
        ids.toSet()
    }.orEmpty()
    return X09StrategySession(file, mode, action, seed, training)
}

internal fun policyCommand(args: List<String>): Int {
    require(args.size >= 2) { "meta-policy status|revoke|restore|retract STATE [VERSION] [TRAINING_ID]" }
    val policy = X09StrategySession(Path.of(args[1]), X09Mode.FIXED)
    val status = when (args[0]) {
        "status" -> { require(args.size == 2); policy.status() }
        "revoke" -> { require(args.size == 3); policy.revoke(args[2].toLong()) }
        "restore" -> { require(args.size == 3); policy.restore(args[2].toLong()) }
        "retract" -> { require(args.size == 4); policy.retractFeedback(args[3], args[2].toLong()) }
        else -> error("POLICY_ADMIN_ACTION")
    }
    println(listOf(status.version, status.enabled, status.activeFeedback, status.feedbackSpent).joinToString("\t"))
    return 0
}

private fun boundedRows(path: String, header: String, width: Int): List<List<String>> {
    val file = Path.of(path).toRealPath()
    require(Files.size(file) <= 262_144) { "CAPABILITY_SUITE_SIZE" }
    return Files.newBufferedReader(file, UTF_8).use { reader ->
        require(reader.readLine()?.removePrefix("\uFEFF") == header) { "CAPABILITY_SUITE_HEADER" }
        reader.lineSequence().take(129).map { line ->
            line.split('\t').also { require(it.size == width && researchRequestId.matches(it[0])) { "CAPABILITY_SUITE_ROW" } }
        }.toList().also { require(it.size in 1..128 && it.map { row -> row[0] }.toSet().size == it.size) { "CAPABILITY_SUITE_RECORD_BUDGET" } }
    }
}

private fun verification(path: String): List<VerificationCase> =
    boundedRows(path, "id\targuments\texpected", 3).map { row ->
        VerificationCase(row[0], requireNotNull(capArgs(row[1])) { "CAPABILITY_CASE_ARGUMENTS" },
            EvalResult.Known(requireNotNull(capValue(row[2])) { "CAPABILITY_CASE_EXPECTED" }))
    }

private fun pin(text: String): DependencyPin {
    val parts = text.split('@')
    require(parts.size == 3 && identifier.matches(parts[0]) && pinHash.matches(parts[2])) { "COMPOSITION_PIN" }
    val version = parts[1].toInt()
    require(version > 0) { "COMPOSITION_PIN_VERSION" }
    return DependencyPin(parts[0], version, parts[2])
}

private fun show(receipt: LearningReceipt) {
    println(listOf(receipt.status, receipt.id, receipt.version.toString(), receipt.contentHash, receipt.reason,
        receipt.evidenceHash, receipt.verified.toString(), receipt.verificationCount.toString(), receipt.activationId,
        receipt.generated.toString(), receipt.surviving.toString()).joinToString("\t", transform = ::escaped))
}

/**
 * Parses compact semantic profile spec for `meta-capability teach`:
 * e.g. `in:raw=role:raw_temp,unit:celsius,scope:thermal;out=role:adj_temp,unit:celsius,scope:thermal`
 */
private fun parseSemanticsSpec(spec: String): TypedSemanticProfile {
    val inputs = linkedMapOf<String, SlotSemantics>()
    var output = SlotSemantics()
    for (segment in spec.split(';').map(String::trim).filter(String::isNotEmpty)) {
        fun slotOf(body: String): SlotSemantics {
            var role = ""
            var unit = ""
            var scope = "general"
            for (kv in body.split(',').map(String::trim).filter(String::isNotEmpty)) {
                val k = kv.substringBefore(':').trim().lowercase()
                val v = kv.substringAfter(':', "").trim()
                when (k) {
                    "role" -> role = v
                    "unit" -> unit = v
                    "scope" -> scope = v
                }
            }
            return SlotSemantics(role, unit, scope)
        }
        when {
            segment.startsWith("in:") -> {
                val rest = segment.removePrefix("in:")
                val name = rest.substringBefore('=').trim()
                val body = rest.substringAfter('=', "").trim()
                require(identifier.matches(name)) { "INVALID_SEMANTIC_INPUT_NAME" }
                inputs[name] = slotOf(body)
            }
            segment.startsWith("out=") -> {
                output = slotOf(segment.removePrefix("out=").trim())
            }
            else -> error("INVALID_SEMANTIC_SPEC_SEGMENT: $segment")
        }
    }
    return TypedSemanticProfile(inputs, output)
}

internal fun capabilityCommand(
    args: List<String>,
    lifecyclePublisher: CapabilityLifecyclePublisher = CapabilityLifecyclePublisher.NOOP,
): Int {
    require(args.size >= 2) { "meta-capability teach|persist|revoke|restore|manual STATE ..." }
    LearnedKernel(Path.of(args[1]), lifecyclePublisher).use { learner ->
        when (args[0]) {
            "teach" -> {
                require(args.size in 9..10) { "teach STATE ID VERSION PURPOSE INPUT_SCHEMA OUTPUT_TYPE AST_FILE CASES_TSV [SEMANTICS_SPEC]" }
                val ast = Path.of(args[7]).toRealPath()
                require(Files.size(ast) <= 1_048_576) { "CAPABILITY_AST_FILE_BUDGET" }
                val def = CapabilityDefinition(args[2], args[3].toInt(), capSchema(args[5]),
                    requireNotNull(capType(args[6])) { "CAPABILITY_RESULT_TYPE" }, CapabilityJson.decode(Files.readString(ast, UTF_8)))
                val sem = args.getOrNull(9)?.takeIf(String::isNotBlank)?.let(::parseSemanticsSpec)
                show(learner.teachTyped(def, verification(args[8]), args[4], sem))
            }
            "persist" -> {
                require(args.size == 6) { "persist STATE ID VERSION COMPOSE_REQUEST UNLABELED_CASES_TSV" }
                val semParsed = requireNotNull(GoalSyntaxParser.parseSemanticCompose(args[4])) { "COMPOSITION_GOAL_SYNTAX_OR_TYPE" }
                val goal = requireNotNull(parseComposition(semParsed.normalizedComposeText)) { "COMPOSITION_GOAL_SYNTAX_OR_TYPE" }
                val inputs = boundedRows(args[5], "id\targuments", 2).map { requireNotNull(capArgs(it[1])) }
                show(learner.persistComposition(args[2], args[3].toInt(), goal.purpose, goal.args, goal.output, inputs, semParsed.semantics))
            }
            "revoke" -> {
                require(args.size == 5 && pinHash.matches(args[4])) { "revoke STATE ID VERSION EVIDENCE_SHA256" }
                show(learner.revoke(args[2], args[3].toInt(), "research_authorized_revocation", args[4]))
            }
            "restore" -> {
                require(args.size == 6) { "restore STATE ID FROM_VERSION TO_VERSION CASES_TSV" }
                show(learner.restoreTyped(args[2], args[3].toInt(), args[4].toInt(), verification(args[5])))
            }
            "manual" -> {
                require(args.size in 5..6) { "manual STATE FIRST_PIN SECOND_PIN COMPOSE_REQUEST [NEW_TRACE]" }
                val semParsed = requireNotNull(GoalSyntaxParser.parseSemanticCompose(args[4])) { "COMPOSITION_GOAL_SYNTAX_OR_TYPE" }
                val goal = requireNotNull(parseComposition(semParsed.normalizedComposeText)) { "COMPOSITION_GOAL_SYNTAX_OR_TYPE" }
                val answer = learner.executeManualComposition(goal.purpose, goal.args, goal.output, pin(args[2]), pin(args[3]), semParsed.semantics)
                val id = artifactId("manual-reference-request", args[4])
                val result = if (args.size == 6) Files.newBufferedWriter(Path.of(args[5]), UTF_8, CREATE_NEW, WRITE).use { writer ->
                    writer.appendLine(traceHeader)
                    val trace = ExecutionTrace("manual-reference", { writer.appendLine(it.wire()) })
                    trace.emit("INPUT", "PRODUCED", output = id)
                    recordComposition(answer, trace, id)
                } else recordComposition(answer, ExecutionTrace("manual-reference", {}), id)
                println(listOf(result.status, result.value, result.reason).joinToString("\t", transform = ::escaped))
            }
            else -> error("CAPABILITY_ADMIN_ACTION")
        }
    }
    return 0
}
