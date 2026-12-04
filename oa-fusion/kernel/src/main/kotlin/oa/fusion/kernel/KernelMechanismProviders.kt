// Gemini 4 Neon, 2026-12-04. Pure Kotlin MechanismProviders wrapping existing FormalKernel, IOC, PG, and DMRV kernels.
// Also provides a standalone, non-exam GenericRangeNormalizationProvider for A2 extensibility verification
// (NOT wired into default providers; registered only by host configuration or Spring @Bean).
package oa.fusion.kernel

import logic.e3.dmrv.DmrvAction
import logic.e3.dmrv.DmrvExample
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
import oa.fusion.kernel.internal.ProviderDigests

/**
 * Shared formal calculation provider (ES-FORMAL, FORMAL-LOGIC, FORMAL-CODE).
 * Handles direct MATH/LOGIC/CODE requests AND cross-mechanism sub-goals dispatched from L2G/SL2 language projection.
 */
class FormalCalculationProvider : MechanismProvider {
    override val providerId: String = "provider-formal-kernel"
    override val mechanismId: String = "ES-FORMAL"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("MATH", "LOGIC", "CODE")
    override val priority: Int = 50

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        val op = goal.operation
        if (op !in setOf("math_eval", "math_binary", "logic_eval", "code_eval")) return emptyList()
        val mech = when (op) {
            "logic_eval" -> "FORMAL-LOGIC"
            "code_eval" -> "FORMAL-CODE"
            else -> "ES-FORMAL"
        }
        val contract = when (op) {
            "math_binary" -> SemanticContract(
                inputs = mapOf(
                    "left" to SemanticSlot("left", "Decimal", "operand"),
                    "right" to SemanticSlot("right", "Decimal", "operand"),
                    "operator" to SemanticSlot("operator", "String", "arithmetic_op"),
                ),
                output = SemanticSlot("result", "Decimal", "quantity", goal.expectedOutput?.unit.orEmpty()),
            )
            "logic_eval" -> SemanticContract(output = SemanticSlot("result", "Bool3", "truth_value"))
            "code_eval" -> SemanticContract(output = SemanticSlot("result", "Any", "expression_value"))
            else -> SemanticContract(output = SemanticSlot("result", "Decimal", "arithmetic_value"))
        }
        val id = "formal.$op"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mech,
                contentHash = ProviderDigests.sha256(id, version, mech),
                purpose = goal.purpose.ifBlank { op },
                domain = goal.domain,
                contract = contract,
                state = CapabilityLifecycleState.ACTIVE,
                origin = "builtin_formal_kernel",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val mech = selected.mechanismId
        if (mech in goal.disabledMechanisms || "ES-FORMAL" in goal.disabledMechanisms) {
            context.emitTrace(FdaReference(mech, "NO_RESULT", goal.upstreamArtifactRefs, reason = "MECHANISM_DISABLED"))
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/$mech",
                providerId = providerId,
                mechanismId = mech,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "UNRESOLVED",
                failureCode = CapabilityFailureCode.DISABLED,
                reason = "MECHANISM_DISABLED",
                elapsedNanos = System.nanoTime() - start,
                consumedArtifactRefs = goal.upstreamArtifactRefs,
            )
        }
        context.emitTrace(FdaReference(mech, "CONSUMED", goal.upstreamArtifactRefs))
        val onOp: (String) -> Unit = { actual ->
            context.emitTrace(FdaReference(actual, "CONSUMED", goal.upstreamArtifactRefs, reason = "KERNEL_OPERATION"))
        }
        val answer: FormalResult = when (goal.operation) {
            "math_binary" -> {
                val left = goal.arguments["left"]?.value.orEmpty()
                val right = goal.arguments["right"]?.value.orEmpty()
                val operator = goal.arguments["operator"]?.value.orEmpty()
                val unit = goal.arguments["left"]?.unit?.ifBlank { goal.expectedOutput?.unit.orEmpty() }
                    ?: goal.expectedOutput?.unit.orEmpty()
                FormalKernel.math(operator, left, right, unit, onOperation = onOp)
            }
            "math_eval" -> {
                val parts = mathGrammar.matchEntire(goal.rawInput.trim())?.groupValues
                if (parts == null) FormalResult("REJECTED", reason = "MATH_SYNTAX")
                else FormalKernel.math(parts[2], parts[1], parts[3], onOperation = onOp)
            }
            "logic_eval" -> FormalKernel.logic(goal.rawInput, onOp)
            "code_eval" -> FormalKernel.code(goal.rawInput, onOp)
            else -> FormalResult("REJECTED", reason = "UNSUPPORTED_FORMAL_OPERATION")
        }
        val artifact = "formal:" + ProviderDigests.sha256("formal", answer.status, answer.value, answer.reason)
        context.emitTrace(
            FdaReference(
                mechanism = mech,
                event = if (answer.status == "OK") "PRODUCED" else "NO_RESULT",
                inputRefs = goal.upstreamArtifactRefs,
                outputRef = artifact,
                reason = answer.reason,
                contentHash = artifact.substringAfter(':'),
            ),
        )
        val failure = when (answer.status) {
            "OK" -> CapabilityFailureCode.NONE
            "RESOURCE_LIMIT" -> CapabilityFailureCode.BUDGET_EXCEEDED
            "REJECTED" -> if (answer.reason.contains("SYNTAX")) CapabilityFailureCode.SYNTAX_ERROR else CapabilityFailureCode.EXECUTION_ERROR
            else -> CapabilityFailureCode.UNSOLVABLE
        }
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/$mech",
            providerId = providerId,
            mechanismId = mech,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = answer.status,
            value = answer.value,
            outputType = selected.contract.output.programType,
            outputUnit = goal.expectedOutput?.unit.orEmpty(),
            outputRole = selected.contract.output.semanticRole,
            failureCode = failure,
            reason = answer.reason,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = 1,
            consumedArtifactRefs = goal.upstreamArtifactRefs,
            producedArtifactRef = artifact,
            evidence = listOf(artifact),
        )
    }

    companion object {
        private val mathGrammar = Regex("([+-]?\\d+(?:\\.\\d+)?)\\s*([+*/-])\\s*([+-]?\\d+(?:\\.\\d+)?)")
    }
}

/**
 * IOC formal derivation provider (IOC-REG), reusing HistoricalIoc with explicit physical unit & type verification.
 */
class IocDerivationProvider : MechanismProvider {
    override val providerId: String = "provider-ioc-derivation"
    override val mechanismId: String = "IOC-REG"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("MATH")
    override val priority: Int = 20

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation != "ioc_derive") return emptyList()
        val id = "ioc.derive"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = ProviderDigests.sha256(id, version, mechanismId),
                purpose = goal.purpose.ifBlank { "derive" },
                domain = "MATH",
                contract = SemanticContract(
                    output = SemanticSlot("derived_quantity", "Decimal", "physical_quantity", scope = "ioc_physics"),
                ),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "historical_ioc_registry",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val text = goal.rawInput.trim()
        val parsed = derive.matchEntire(text)
        if (parsed == null) {
            return rejected(goal, selected, start, CapabilityFailureCode.SYNTAX_ERROR, "IOC_GOAL_SYNTAX")
        }
        if ("IOC-REG" in goal.disabledMechanisms) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/IOC-REG",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "UNRESOLVED",
                failureCode = CapabilityFailureCode.DISABLED,
                reason = "MECHANISM_DISABLED",
                elapsedNanos = System.nanoTime() - start,
            )
        }
        val facts = parsed.groupValues[4].split(';').mapIndexed { index, item ->
            val observed = fact.matchEntire(item.trim())
                ?: return rejected(goal, selected, start, CapabilityFailureCode.SYNTAX_ERROR, "IOC_FACT_SYNTAX")
            IocFact(observed.groupValues[1], observed.groupValues[2], observed.groupValues[3], observed.groupValues[4], "fact-$index")
        }
        if (facts.size > 32) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/IOC-REG",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "RESOURCE_LIMIT",
                failureCode = CapabilityFailureCode.BUDGET_EXCEEDED,
                reason = "IOC_FACT_BUDGET",
                elapsedNanos = System.nanoTime() - start,
            )
        }
        val bindings = facts.associate { row ->
            val ref = "hypothetical-fact:" + ProviderDigests.sha256("hypothetical-fact", row.toString())
            context.emitTrace(FdaReference("IOC-FACT-PORT", "PRODUCED", goal.upstreamArtifactRefs, ref, "REQUEST_SCOPE_ONLY"))
            row.evidence to ref
        }
        val answer = HistoricalIoc.solve(
            parsed.groupValues[1],
            parsed.groupValues[2],
            facts,
            shape = parsed.groupValues[3].ifBlank { null },
        )
        val utilized = answer.evidence.map(bindings::getValue).distinct()
        val artifact = "ioc-verdict:" + ProviderDigests.sha256("ioc-verdict", answer.status, answer.value, answer.unit, answer.reason)
        if (utilized.isNotEmpty()) {
            context.emitTrace(FdaReference("IOC-REG", "CONSUMED", utilized, reason = answer.methods.joinToString(",")))
        }
        context.emitTrace(
            FdaReference(
                "IOC-REG",
                if (answer.status == "SUCCESS") "PRODUCED" else "NO_RESULT",
                goal.upstreamArtifactRefs + utilized,
                artifact,
                "status=${answer.status}|methods=" + answer.methods.joinToString(","),
            ),
        )
        val (status, value, reason, failure) = when (answer.status) {
            "SUCCESS" -> Quad("OK", listOf(answer.value, answer.unit).filter(String::isNotBlank).joinToString(" "), "", CapabilityFailureCode.NONE)
            "TYPE_MISMATCH" -> Quad("REJECTED", "", answer.status, CapabilityFailureCode.TYPE_MISMATCH)
            else -> Quad("UNRESOLVED", "", answer.status, CapabilityFailureCode.UNSOLVABLE)
        }
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/IOC-REG",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = status,
            value = value,
            outputType = "Decimal",
            outputUnit = answer.unit,
            outputRole = parsed.groupValues[1],
            failureCode = failure,
            reason = reason,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = facts.size + 1,
            consumedArtifactRefs = goal.upstreamArtifactRefs + utilized,
            producedArtifactRef = artifact,
            evidence = listOf(artifact),
        )
    }

    private data class Quad(val status: String, val value: String, val reason: String, val failure: CapabilityFailureCode)

    private fun rejected(
        goal: CapabilityGoal,
        selected: AcquiredCapability,
        start: Long,
        code: CapabilityFailureCode,
        reason: String,
    ) = CapabilityInvocation(
        invocationId = "${goal.requestId}/inv/IOC-REG",
        providerId = providerId,
        mechanismId = mechanismId,
        capabilityId = selected.id,
        capabilityVersion = selected.version,
        contentHash = selected.contentHash,
        status = "REJECTED",
        failureCode = code,
        reason = reason,
        elapsedNanos = System.nanoTime() - start,
    )

    companion object {
        private const val symbol = "[A-Za-z][A-Za-z0-9_-]{0,63}"
        private const val number = "[+-]?[0-9]{1,32}(?:\\.[0-9]{1,32})?"
        private val derive = Regex("derive ($symbol)\\(($symbol)\\)(?: with ($symbol))? from (.+)")
        private val fact = Regex("($symbol)\\(($symbol)\\)=($number) ([A-Za-z0-9/]{1,16})")
    }
}

/**
 * PG support-domain numerical program induction provider (PG-LEARN -> PG-EXECUTE).
 */
class PgInductionProvider : MechanismProvider {
    override val providerId: String = "provider-pg-induction"
    override val mechanismId: String = "PG-LEARN"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("MATH", "CODE")
    override val priority: Int = 20

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation != "pg_predict") return emptyList()
        val id = "pg.predict"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = ProviderDigests.sha256(id, version, mechanismId),
                purpose = "predict",
                domain = goal.domain,
                contract = SemanticContract(output = SemanticSlot("prediction", "Int64", "induced_numeric_prediction")),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "historical_pg_induction",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val parsed = fit.matchEntire(goal.rawInput.trim())
            ?: return fail(goal, selected, start, "REJECTED", CapabilityFailureCode.SYNTAX_ERROR, "NUMERIC_GOAL_SYNTAX")
        if ("PG-LEARN" in goal.disabledMechanisms) {
            return fail(goal, selected, start, "UNRESOLVED", CapabilityFailureCode.DISABLED, "MECHANISM_DISABLED")
        }
        val probe = parsed.groupValues[1].toLong()
        val observations = linkedMapOf<Long, Long>()
        for (entry in parsed.groupValues[2].split(',')) {
            val pair = entry.trim().split(':').map { it.toLongOrNull() }
            if (pair.size != 2 || pair[0] == null || pair[1] == null || observations.putIfAbsent(pair[0]!!, pair[1]!!) != null) {
                return fail(goal, selected, start, "REJECTED", CapabilityFailureCode.SYNTAX_ERROR, "NUMERIC_OBSERVATION_SYNTAX")
            }
        }
        if (probe in observations || probe !in -HistoricalProgramLearning.maxInput..HistoricalProgramLearning.maxInput) {
            return fail(goal, selected, start, "REJECTED", CapabilityFailureCode.BUDGET_EXCEEDED, "NUMERIC_PROBE_NOT_HELD_OUT")
        }
        val actual = HistoricalProgramLearning.induce(observations, ((0L..9L).toList() + observations.keys + probe).distinct())
        val program = actual.program
        val model = "pg-model:" + ProviderDigests.sha256("pg-model", actual.status, program.toString(), actual.nextQuery.toString())
        context.emitTrace(
            FdaReference(
                "PG-LEARN",
                if (program == null) "NO_RESULT" else "PRODUCED",
                goal.upstreamArtifactRefs,
                model,
                "remaining=${actual.candidateCount}|next=${actual.nextQuery}",
            ),
        )
        if (program == null) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/PG-LEARN",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "UNRESOLVED",
                failureCode = CapabilityFailureCode.UNSOLVABLE,
                reason = actual.status,
                elapsedNanos = System.nanoTime() - start,
                producedArtifactRef = model,
                evidence = listOf(model),
            )
        }
        val value = program.predict(probe).toString()
        val prediction = "pg-result:" + ProviderDigests.sha256("pg-result", model, probe.toString(), value)
        context.emitTrace(FdaReference("PG-EXECUTE", "CONSUMED", listOf(model), prediction, "REQUEST_LOCAL_MODEL"))
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/PG-LEARN",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = "OK",
            value = value,
            outputType = "Int64",
            outputRole = "induced_numeric_prediction",
            failureCode = CapabilityFailureCode.NONE,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = actual.candidateCount.coerceAtLeast(1),
            consumedArtifactRefs = goal.upstreamArtifactRefs + listOf(model),
            producedArtifactRef = prediction,
            evidence = listOf(prediction),
        )
    }

    private fun fail(
        goal: CapabilityGoal,
        selected: AcquiredCapability,
        start: Long,
        status: String,
        code: CapabilityFailureCode,
        reason: String,
    ) = CapabilityInvocation(
        invocationId = "${goal.requestId}/inv/PG-LEARN",
        providerId = providerId,
        mechanismId = mechanismId,
        capabilityId = selected.id,
        capabilityVersion = selected.version,
        contentHash = selected.contentHash,
        status = status,
        failureCode = code,
        reason = reason,
        elapsedNanos = System.nanoTime() - start,
    )

    companion object {
        private val fit = Regex("predict ([+-]?[0-9]{1,10}) from (.+)")
    }
}

/**
 * DMRV / X09 strategy synthesis provider (DMRV-SELECT).
 */
class DmrvStrategyProvider : MechanismProvider {
    override val providerId: String = "provider-dmrv-strategy"
    override val mechanismId: String = "DMRV-SELECT"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("LOGIC")
    override val priority: Int = 20

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation != "dmrv_synthesize") return emptyList()
        val id = "dmrv.bit_synthesize"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = ProviderDigests.sha256(id, version, mechanismId),
                purpose = "synthesize",
                domain = "LOGIC",
                contract = SemanticContract(output = SemanticSlot("bit_prediction", "Bool3", "synthesized_bit_predicate")),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "historical_dmrv_strategy",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val parsed = bits.matchEntire(goal.rawInput.trim())
            ?: return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/DMRV-SELECT",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "REJECTED",
                failureCode = CapabilityFailureCode.SYNTAX_ERROR,
                reason = "FINITE_BIT_GOAL_SYNTAX",
                elapsedNanos = System.nanoTime() - start,
            )
        val observations = parsed.groupValues[2].split(',').map { raw ->
            val pair = raw.trim().split(':')
            val number = pair.getOrNull(0)?.toIntOrNull()
            val label = pair.getOrNull(1)?.toBooleanStrictOrNull()
            if (pair.size != 2 || number == null || label == null || number !in 0..15) {
                return CapabilityInvocation(
                    invocationId = "${goal.requestId}/inv/DMRV-SELECT",
                    providerId = providerId,
                    mechanismId = mechanismId,
                    capabilityId = selected.id,
                    capabilityVersion = selected.version,
                    contentHash = selected.contentHash,
                    status = "REJECTED",
                    failureCode = CapabilityFailureCode.SYNTAX_ERROR,
                    reason = "BIT_OBSERVATION_SYNTAX",
                    elapsedNanos = System.nanoTime() - start,
                )
            }
            DmrvExample(number, label)
        }
        val contextual = "DMRV-SELECT" !in goal.disabledMechanisms
        val strategy = if (contextual) ResearchRequest.Strategy.Empirical(true) else ResearchRequest.Strategy.Fixed(DmrvAction.ADD_BINARY)
        val route = if (contextual) "DMRV-SELECT" else "FIXED-BINARY-STRATEGY"
        val answer = HistoricalResearchKernel.evaluate(
            ResearchRequest.Synthesis(parsed.groupValues[1].toInt(), observations, strategy),
            goal.disabledMechanisms - "DMRV-SELECT",
        )
        val verdict = "bit-verdict:" + ProviderDigests.sha256("bit-verdict", answer.result.value, answer.result.reason, answer.evidence["action"].orEmpty())
        val chosen = answer.evidence["action"]
        if (chosen != null) {
            context.emitTrace(FdaReference(route, "CONSUMED", goal.upstreamArtifactRefs, reason = "search_space=$chosen"))
        }
        context.emitTrace(
            FdaReference(
                route,
                if (answer.result.status == "OK") "PRODUCED" else "NO_RESULT",
                goal.upstreamArtifactRefs,
                verdict,
                "candidates=" + answer.evidence["candidate_count"].orEmpty(),
            ),
        )
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/$route",
            providerId = providerId,
            mechanismId = route,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = answer.result.status,
            value = answer.result.value,
            outputType = "Bool3",
            outputRole = "synthesized_bit_predicate",
            failureCode = if (answer.result.status == "OK") CapabilityFailureCode.NONE else CapabilityFailureCode.UNSOLVABLE,
            reason = answer.result.reason,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = answer.evidence["candidate_count"]?.toIntOrNull() ?: 1,
            consumedArtifactRefs = goal.upstreamArtifactRefs,
            producedArtifactRef = verdict,
            evidence = listOf(verdict),
        )
    }

    companion object {
        private val bits = Regex("synthesize bit\\(([0-9]{1,2})\\) from (.+)")
    }
}

/**
 * OA-FUSION-02 A2 generic extensibility test provider (completely unrelated to exam answers).
 * NOT registered in the central router or default core provider list; hosts (Spring @Bean or CLI wiring)
 * register it to prove zero-router-edit discovery, semantic unit checking, invocation, and FDA tracing.
 *
 * Computes integer percentage normalization: ((clamped(value, min, max) - min) * 100) / (max - min)
 * Requires Int64 arguments `value`, `min`, `max` sharing compatible units and `min < max`.
 */
class GenericRangeNormalizationProvider : MechanismProvider {
    override val providerId: String = "provider-ext-range-normalization"
    override val mechanismId: String = "EXT-RANGE-NORM"
    override val version: String = "oa-fusion-02-ext-v1"
    override val supportedDomains: Set<String> = setOf("MATH", "CODE")
    override val priority: Int = 80

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation != "invoke" || !goal.purpose.equals("range_normalize", ignoreCase = true)) {
            return emptyList()
        }
        val id = "ext.range_normalize"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = ProviderDigests.sha256(id, version, mechanismId),
                purpose = "range_normalize",
                domain = goal.domain,
                contract = SemanticContract(
                    inputs = mapOf(
                        "value" to SemanticSlot("value", "Int64", "measurement"),
                        "min" to SemanticSlot("min", "Int64", "lower_bound"),
                        "max" to SemanticSlot("max", "Int64", "upper_bound"),
                    ),
                    output = SemanticSlot("normalized", "Int64", "normalized_ratio", "percent"),
                    preconditions = listOf("min < max", "consistent_units(value, min, max)"),
                ),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "host_registered_extension_provider",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        if (mechanismId in goal.disabledMechanisms) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/$mechanismId",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "UNRESOLVED",
                failureCode = CapabilityFailureCode.DISABLED,
                reason = "MECHANISM_DISABLED",
                elapsedNanos = System.nanoTime() - start,
            )
        }
        val vArg = goal.arguments["value"]
        val minArg = goal.arguments["min"]
        val maxArg = goal.arguments["max"]
        if (vArg == null || minArg == null || maxArg == null) {
            return reject(context, goal, selected, start, CapabilityFailureCode.SYNTAX_ERROR, "MISSING_REQUIRED_ARGUMENTS")
        }
        val units = listOf(vArg.unit, minArg.unit, maxArg.unit).filter(String::isNotBlank).map(String::lowercase).distinct()
        if (units.size > 1) {
            return reject(context, goal, selected, start, CapabilityFailureCode.UNIT_MISMATCH, "INCONSISTENT_INPUT_UNITS")
        }
        val v = vArg.value.toLongOrNull()
        val lo = minArg.value.toLongOrNull()
        val hi = maxArg.value.toLongOrNull()
        if (v == null || lo == null || hi == null) {
            return reject(context, goal, selected, start, CapabilityFailureCode.TYPE_MISMATCH, "EXPECTED_INT64_ARGUMENTS")
        }
        if (lo >= hi) {
            return reject(context, goal, selected, start, CapabilityFailureCode.UNSOLVABLE, "INVALID_RANGE_BOUNDS")
        }
        context.emitTrace(FdaReference(mechanismId, "CONSUMED", goal.upstreamArtifactRefs, reason = "EXT_PROVIDER_BOUND"))
        val clamped = v.coerceIn(lo, hi)
        val pct = ((clamped - lo) * 100L) / (hi - lo)
        val artifact = "ext-range-norm:" + ProviderDigests.sha256("ext-range-norm", pct.toString(), lo.toString(), hi.toString())
        context.emitTrace(
            FdaReference(
                mechanismId,
                "PRODUCED",
                goal.upstreamArtifactRefs,
                artifact,
                "unit=percent|clamped=$clamped",
                contentHash = artifact.substringAfter(':'),
            ),
        )
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/$mechanismId",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = "OK",
            value = pct.toString(),
            outputType = "Int64",
            outputUnit = "percent",
            outputRole = "normalized_ratio",
            failureCode = CapabilityFailureCode.NONE,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = 1,
            consumedArtifactRefs = goal.upstreamArtifactRefs,
            producedArtifactRef = artifact,
            evidence = listOf(artifact),
        )
    }

    private fun reject(
        context: CapabilityExecutionContext,
        goal: CapabilityGoal,
        selected: AcquiredCapability,
        start: Long,
        code: CapabilityFailureCode,
        reason: String,
    ): CapabilityInvocation {
        context.emitTrace(FdaReference(mechanismId, "REJECTED", goal.upstreamArtifactRefs, reason = reason))
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/$mechanismId",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = "REJECTED",
            failureCode = code,
            reason = reason,
            elapsedNanos = System.nanoTime() - start,
        )
    }
}
