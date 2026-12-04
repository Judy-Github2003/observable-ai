// Gemini 4 Neon, 2026-12-04. Runtime-level MechanismProviders integrating B0/X10/P3, V2/SD/E3,
// GSC/SSE/SL2/L2G (with real cross-mechanism dispatch to FormalCalculationProvider), X09, and X11 diagnostics.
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
import oa.fusion.contract.TypedArgument
import oa.fusion.kernel.DmrvStrategyProvider
import oa.fusion.kernel.FormalCalculationProvider
import oa.fusion.kernel.HistoricalEbp
import oa.fusion.kernel.HistoricalLearning
import oa.fusion.kernel.IocDerivationProvider
import oa.fusion.kernel.LearnedKernel
import oa.fusion.kernel.PgInductionProvider
import oa.fusion.kernel.PlanningFeedback
import oa.fusion.kernel.X09StrategySession
import oa.fusion.language.LanguageMode
import oa.fusion.language.LanguageRuntime
import oa.fusion.language.LanguageStatus
import oa.fusion.language.QuantityIdentity
import oa.fusion.language.QuantityPlan
import oa.fusion.language.Scope
import oa.fusion.language.StructureKind
import oa.fusion.runtime.internal.GoalSyntaxParser
import java.math.BigInteger

internal const val ATT_LEARNER = "learner"
internal const val ATT_KNOWLEDGE = "knowledge"
internal const val ATT_LANGUAGE = "language"
internal const val ATT_EXACT_RECALL = "exactRecall"
internal const val ATT_X09 = "x09"
internal const val ATT_TRACE = "trace"
internal const val ATT_CHART_COUNTER = "chartCounter"
internal const val ATT_SEMANTIC_MODE = "semanticMode"
internal const val ATT_TEACHER_WORDS = "teacherWords"
internal const val ATT_RUN_ID = "runId"

/**
 * B0 capability, V2/Historical predicate, and X10/P3 recursive composition provider.
 * Reuses the single B0 SQLite CapabilityRegistry via LearnedKernel (no parallel DB).
 */
class B0CapabilityProvider : MechanismProvider {
    override val providerId: String = "provider-b0-capability"
    override val mechanismId: String = "B0-COMBINE"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("MATH", "LOGIC", "CODE")
    override val priority: Int = 15

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation !in setOf("x10_compose", "v2_predicate")) return emptyList()
        val mech = if (goal.operation == "x10_compose") "B0-COMBINE" else "B0-REG"
        val id = "b0.${goal.operation}"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mech,
                contentHash = artifactId("cap", id, version, mech).substringAfter(':'),
                purpose = goal.purpose.ifBlank { goal.operation },
                domain = goal.domain,
                contract = SemanticContract(output = SemanticSlot("result", "Any", goal.operation)),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "b0_sqlite_capability_registry",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val learner = context.attachment(ATT_LEARNER, LearnedKernel::class.java)
        val trace = context.attachment(ATT_TRACE, ExecutionTrace::class.java)
        val inputRef = goal.upstreamArtifactRefs.firstOrNull().orEmpty()
        if (trace == null) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/${selected.mechanismId}",
                providerId = providerId,
                mechanismId = selected.mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "REJECTED",
                failureCode = CapabilityFailureCode.UNAVAILABLE,
                reason = "EXECUTION_TRACE_UNAVAILABLE",
                elapsedNanos = System.nanoTime() - start,
            )
        }

        val runResult = when (goal.operation) {
            "x10_compose" -> {
                val parsed = GoalSyntaxParser.parseSemanticCompose(goal.rawInput)
                if (parsed == null) {
                    RunResult("REJECTED", reason = "COMPOSITION_GOAL_SYNTAX_OR_TYPE")
                } else {
                    resolveComposition(parsed.normalizedComposeText, learner, goal.disabledMechanisms, inputRef, trace, parsed.semantics)
                }
            }
            "v2_predicate" -> {
                val prefix = goal.metadata["predicatePrefix"].orEmpty()
                val parsed = parseGoal(goal.rawInput.trim().substring(prefix.length))
                if (parsed == null) RunResult("REJECTED", reason = "PREDICATE_GOAL_SYNTAX")
                else resolveGoal(parsed, goal.domain == "MATH", learner, goal.disabledMechanisms, inputRef, trace)
            }
            else -> RunResult("REJECTED", reason = "UNSUPPORTED_B0_OPERATION")
        }

        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/${selected.mechanismId}",
            providerId = providerId,
            mechanismId = selected.mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = runResult.status,
            value = runResult.value,
            failureCode = mapFailure(runResult.status, runResult.reason),
            reason = runResult.reason,
            elapsedNanos = System.nanoTime() - start,
            stepsUsed = 1,
            consumedArtifactRefs = goal.upstreamArtifactRefs,
            producedArtifactRef = runResult.evidence.firstOrNull().orEmpty(),
            evidence = runResult.evidence,
        )
    }

    private fun mapFailure(status: String, reason: String): CapabilityFailureCode = when {
        status == "OK" -> CapabilityFailureCode.NONE
        status == "RESOURCE_LIMIT" -> CapabilityFailureCode.BUDGET_EXCEEDED
        reason.contains("revoked", ignoreCase = true) -> CapabilityFailureCode.DEPENDENCY_REVOKED
        reason.contains("AMBIGUOUS", ignoreCase = true) || reason.contains("COMPETING", ignoreCase = true) -> CapabilityFailureCode.AMBIGUOUS
        reason.contains("INCOMPATIBLE", ignoreCase = true) || reason.contains("TYPE", ignoreCase = true) -> CapabilityFailureCode.TYPE_MISMATCH
        reason.contains("SEMANTIC", ignoreCase = true) -> CapabilityFailureCode.ROLE_MISMATCH
        reason.contains("DISABLED", ignoreCase = true) -> CapabilityFailureCode.DISABLED
        status == "REJECTED" -> CapabilityFailureCode.SYNTAX_ERROR
        else -> CapabilityFailureCode.UNSOLVABLE
    }
}

/**
 * Stateful X09 DMRV strategy provider wired through the unified capability network.
 */
class X09StatefulStrategyProvider : MechanismProvider {
    override val providerId: String = "provider-x09-strategy"
    override val mechanismId: String = "DMRV-SELECT"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("LOGIC")
    override val priority: Int = 12

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        val x09 = context.attachment(ATT_X09, X09StrategySession::class.java) ?: return emptyList()
        if (goal.operation !in setOf("x09_feedback", "dmrv_synthesize")) return emptyList()
        if (goal.operation == "dmrv_synthesize" && "DMRV-SELECT" in goal.disabledMechanisms) return emptyList()
        val id = "x09.${goal.operation}"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = artifactId("cap", id, version, x09.status().version.toString()).substringAfter(':'),
                purpose = goal.operation,
                domain = "LOGIC",
                contract = SemanticContract(output = SemanticSlot("result", "Any", "x09_strategy")),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "x09_stateful_dmrv",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val x09 = context.attachment(ATT_X09, X09StrategySession::class.java)
        val trace = context.attachment(ATT_TRACE, ExecutionTrace::class.java)
        val runId = context.attachment(ATT_RUN_ID, String::class.java).orEmpty()
        val inputRef = goal.upstreamArtifactRefs.firstOrNull().orEmpty()
        if (x09 == null || trace == null) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/X09",
                providerId = providerId,
                mechanismId = mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "REJECTED",
                failureCode = CapabilityFailureCode.UNAVAILABLE,
                reason = "X09_SESSION_UNAVAILABLE",
                elapsedNanos = System.nanoTime() - start,
            )
        }
        val runResult = historicalGoal(
            RunRequest.Logic(goal.rawInput),
            goal.disabledMechanisms,
            inputRef,
            trace,
            x09,
            runId,
        ) ?: RunResult("UNRESOLVED", reason = "X09_NOT_APPLICABLE")
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/X09",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = runResult.status,
            value = runResult.value,
            failureCode = if (runResult.status == "OK") CapabilityFailureCode.NONE else CapabilityFailureCode.UNSOLVABLE,
            reason = runResult.reason,
            elapsedNanos = System.nanoTime() - start,
            consumedArtifactRefs = goal.upstreamArtifactRefs,
            producedArtifactRef = runResult.evidence.firstOrNull().orEmpty(),
            evidence = runResult.evidence,
        )
    }
}

/**
 * GSC / SSE / SL2 Language and D/D2 zero-search Validation provider.
 * When L2G projects a Chinese transfer or multi-step quantity plan, dispatches typed `math_binary` sub-goals
 * through `context.dispatch(...)` to FormalCalculationProvider, producing real cross-mechanism consumer edges.
 */
class SemanticLanguageProvider : MechanismProvider {
    override val providerId: String = "provider-semantic-language"
    override val mechanismId: String = "GSC-CHART"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("SEMANTIC", "VALIDATE")
    override val priority: Int = 20

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation !in setOf("semantic_analyze", "validate_reference")) return emptyList()
        val mech = if (goal.operation == "validate_reference") "GSC-VALID" else "LANGUAGE-ANALYZE"
        val id = "language.${goal.operation}"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mech,
                contentHash = artifactId("cap", id, version, mech).substringAfter(':'),
                purpose = goal.operation,
                domain = goal.domain,
                contract = SemanticContract(output = SemanticSlot("result", "Any", goal.operation)),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "gsc_sse_sl2_language_runtime",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val language = context.attachment(ATT_LANGUAGE, LanguageRuntime::class.java)
        val trace = context.attachment(ATT_TRACE, ExecutionTrace::class.java)
        val counter = context.attachment(ATT_CHART_COUNTER, ChartCallCounter::class.java)
        val inputRef = goal.upstreamArtifactRefs.firstOrNull().orEmpty()
        if (language == null || trace == null || counter == null) {
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/${selected.mechanismId}",
                providerId = providerId,
                mechanismId = selected.mechanismId,
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = "REJECTED",
                failureCode = CapabilityFailureCode.UNAVAILABLE,
                reason = "LANGUAGE_RUNTIME_UNAVAILABLE",
                elapsedNanos = System.nanoTime() - start,
            )
        }

        if (goal.operation == "validate_reference") {
            val before = counter.onThread()
            val verdict = try {
                val reference = externalReference(goal.rawInput)
                val proof = language.validate(reference.text, reference.candidate)
                if (proof.accepted) RunResult("OK", "valid") else RunResult("REJECTED", reason = proof.reason)
            } catch (invalid: IllegalArgumentException) {
                RunResult("REJECTED", reason = invalid.message ?: "REFERENCE_FORMAT")
            }
            val attempts = counter.onThread() - before
            val outRef = artifactId("validation", verdict.status, verdict.reason)
            trace.emit(
                "GSC-VALID",
                if (verdict.status == "OK") "PRODUCED" else "REJECTED",
                listOf(inputRef),
                outRef,
                "search_attempts=$attempts|" + verdict.reason,
            )
            return CapabilityInvocation(
                invocationId = "${goal.requestId}/inv/GSC-VALID",
                providerId = providerId,
                mechanismId = "GSC-VALID",
                capabilityId = selected.id,
                capabilityVersion = selected.version,
                contentHash = selected.contentHash,
                status = verdict.status,
                value = verdict.value,
                failureCode = if (verdict.status == "OK") CapabilityFailureCode.NONE else CapabilityFailureCode.SYNTAX_ERROR,
                reason = verdict.reason,
                elapsedNanos = System.nanoTime() - start,
                consumedArtifactRefs = listOf(inputRef),
                producedArtifactRef = outRef,
                evidence = listOf(outRef),
            )
        }

        // SEMANTIC analysis + cross-mechanism L2G -> FormalCalculationProvider dispatch
        val knowledge = context.attachment(ATT_KNOWLEDGE, FrozenKnowledge::class.java)
        @Suppress("UNCHECKED_CAST")
        val exactRecall = context.attachment(ATT_EXACT_RECALL, Function1::class.java) as? ((String) -> String?)
        val mode = context.attachment(ATT_SEMANTIC_MODE, LanguageMode::class.java) ?: LanguageMode.CONTEXTUAL
        @Suppress("UNCHECKED_CAST")
        val teacherWords = context.attachment(ATT_TEACHER_WORDS, List::class.java) as? List<String>
        val enabledLanguage = goal.disabledMechanisms + if (knowledge?.hasLexical == true) emptySet() else setOf("SSE-LEX")

        val projected = language.analyze(goal.rawInput, enabledLanguage, mode, teacherWords) { event ->
            if (event.mechanism == "GSC-CHART" && event.disposition == "INVOKED") counter.increment()
            val refs = if (event.mechanism == "GSC-INPUT" && event.inputs.isEmpty()) listOf(inputRef) else event.inputs
            trace.emit(event.mechanism, event.disposition, refs, event.output, event.reason, event.contentHash)
        }
        val transferGoal = projected.goal
        val quantityPlan = projected.quantityPlan
        val projection = projected.projectionOccurrence

        val finalResult: RunResult = if (projected.status != LanguageStatus.ACCEPT || projection == null) {
            val status = if (projected.status == LanguageStatus.REJECT) "REJECTED" else "UNRESOLVED"
            val memoryRef = if (status != "REJECTED" && "V1-EXACT" !in goal.disabledMechanisms) exactRecall?.invoke(goal.rawInput) else null
            if (memoryRef != null) {
                val ref = "v1-unverified:$memoryRef"
                trace.emit("V1-EXACT", "PRODUCED", listOf(inputRef), ref, "EXACT_UNVERIFIED_REFERENCE")
                trace.emit("EVIDENCE-ATTACH", "CONSUMED", listOf(ref), reason = "CONTEXT_ONLY")
                RunResult(status, reason = projected.reason, evidence = listOf(ref))
            } else {
                if (status != "REJECTED" && exactRecall != null && "V1-EXACT" !in goal.disabledMechanisms) {
                    trace.emit("V1-EXACT", "NO_RESULT", listOf(inputRef), reason = "NO_UNVERIFIED_EXACT_MATCH")
                }
                RunResult(status, reason = projected.reason)
            }
        } else if (transferGoal == null && quantityPlan == null) {
            val proposition = projected.propositions.singleOrNull()
            if (proposition == null) RunResult("UNRESOLVED", reason = "NO_UNAMBIGUOUS_ASSERTED_PROPOSITION")
            else {
                val view = listOf(proposition.kind.name, proposition.subject.text, proposition.complement.text).joinToString(":")
                val relRef = artifactId("relation", proposition.scope.name, view)
                trace.emit("RELATION-VIEW", "PRODUCED", listOf(projection), relRef, "READ_ONLY_SCOPE_" + proposition.scope.name)
                if (proposition.scope == Scope.ASSERTED) RunResult("OK", view, evidence = listOf(relRef))
                else RunResult("UNRESOLVED", reason = "NON_ASSERTED_PROPOSITION", evidence = listOf(relRef))
            }
        } else {
            val predicate = projected.events.firstOrNull { it.kind == StructureKind.TRANSFER }
                ?.candidate?.predicate?.text?.trimEnd('了', '过', '着')
            val references = if ("SC-STORE" in goal.disabledMechanisms || predicate.isNullOrEmpty()) emptyList()
            else trace.within("SC-STORE", listOf(projection), "READ_ONLY_PREDICATE_LOOKUP") {
                knowledge?.predicateReferences(predicate).orEmpty()
            }
            if (knowledge?.hasSemantic == true && "SC-STORE" !in goal.disabledMechanisms) {
                for (ref in references) trace.emit("SC-STORE", "PRODUCED", listOf(projection), ref, "AS_SRL_PREDICATE_REFERENCE")
                if (references.isEmpty()) trace.emit("SC-STORE", "NO_RESULT", listOf(projection), reason = "NO_LICENSED_PREDICATE_ROW")
            }
            // Genuine cross-mechanism handoff via UnifiedCapabilityNetwork: Language -> FormalCalculationProvider!
            val answer = if (transferGoal != null) {
                val subGoal = CapabilityGoal(
                    requestId = "${goal.requestId}/l2g-formal",
                    domain = "MATH",
                    operation = "math_binary",
                    purpose = "transfer_balance",
                    rawInput = "${transferGoal.initial} - ${transferGoal.debit}",
                    arguments = mapOf(
                        "left" to TypedArgument("left", transferGoal.initial.toString(), "Decimal", "operand", transferGoal.unit),
                        "right" to TypedArgument("right", transferGoal.debit.toString(), "Decimal", "operand", transferGoal.unit),
                        "operator" to TypedArgument("operator", "-", "String", "arithmetic_op"),
                    ),
                    expectedOutput = SemanticSlot("result", "Decimal", "quantity", transferGoal.unit),
                    disabledMechanisms = goal.disabledMechanisms,
                    upstreamArtifactRefs = listOf(projection),
                )
                val invoked = context.dispatch(subGoal)
                RunResult(invoked.status, invoked.value, invoked.reason, invoked.evidence)
            } else {
                executeQuantityViaNetwork(requireNotNull(quantityPlan), projection, goal, context, trace)
            }
            if (references.isNotEmpty()) trace.emit("EVIDENCE-ATTACH", "CONSUMED", references, reason = "CONTEXT_ONLY")
            answer.copy(evidence = answer.evidence + references)
        }

        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/LANGUAGE-ANALYZE",
            providerId = providerId,
            mechanismId = "LANGUAGE-ANALYZE",
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = finalResult.status,
            value = finalResult.value,
            failureCode = if (finalResult.status == "OK") CapabilityFailureCode.NONE else CapabilityFailureCode.UNSOLVABLE,
            reason = finalResult.reason,
            elapsedNanos = System.nanoTime() - start,
            consumedArtifactRefs = listOf(inputRef),
            producedArtifactRef = finalResult.evidence.firstOrNull().orEmpty(),
            evidence = finalResult.evidence,
        )
    }

    private fun executeQuantityViaNetwork(
        plan: QuantityPlan,
        source: String,
        parentGoal: CapabilityGoal,
        context: CapabilityExecutionContext,
        trace: ExecutionTrace,
    ): RunResult {
        if ("SL2-STATE" in parentGoal.disabledMechanisms || "ES-FORMAL" in parentGoal.disabledMechanisms) {
            return RunResult("UNRESOLVED", reason = "MECHANISM_DISABLED")
        }
        if (plan.initial.groupBy { it.identity }.values.any { entries -> entries.map { it.amount }.distinct().size > 1 }) {
            return RunResult("UNRESOLVED", reason = "CONFLICTING_INITIAL_HOLDING")
        }
        val inventory = plan.initial.associate { it.identity to it.amount }.toMutableMap()
        val sourceRefs = plan.initial.associate { it.identity to source }.toMutableMap()

        fun change(identity: QuantityIdentity, operator: String, quantity: BigInteger, step: Int): RunResult {
            val prior = inventory.getValue(identity)
            val refs = listOf(source, sourceRefs.getValue(identity)).distinct()
            val subGoal = CapabilityGoal(
                requestId = "${parentGoal.requestId}/sl2-step-$step",
                domain = "MATH",
                operation = "math_binary",
                purpose = "inventory_transition",
                rawInput = "$prior $operator $quantity",
                arguments = mapOf(
                    "left" to TypedArgument("left", prior.toString(), "Decimal", "operand", identity.unit),
                    "right" to TypedArgument("right", quantity.toString(), "Decimal", "operand", identity.unit),
                    "operator" to TypedArgument("operator", operator, "String", "arithmetic_op"),
                ),
                expectedOutput = SemanticSlot("result", "Decimal", "quantity", identity.unit),
                disabledMechanisms = parentGoal.disabledMechanisms,
                upstreamArtifactRefs = refs,
            )
            val invoked = context.dispatch(subGoal)
            if (invoked.status == "OK") {
                inventory[identity] = invoked.value.toBigInteger()
                if (invoked.producedArtifactRef.isNotEmpty()) sourceRefs[identity] = invoked.producedArtifactRef
            }
            return RunResult(invoked.status, invoked.value, invoked.reason, invoked.evidence)
        }

        var step = 0
        for (movement in plan.movements) {
            val amount = inventory[movement.from] ?: return RunResult("UNRESOLVED", reason = "UNKNOWN_SOURCE_HOLDING")
            if (amount < movement.amount || movement.amount.signum() < 0 || movement.from == movement.to ||
                movement.from.item != movement.to.item || movement.from.unit != movement.to.unit
            ) return RunResult("UNRESOLVED", reason = "INCONSISTENT_EVENT_QUANTITIES")

            val debit = change(movement.from, "-", movement.amount, ++step)
            if (debit.status != "OK") return debit
            if (movement.to in inventory) {
                val credit = change(movement.to, "+", movement.amount, ++step)
                if (credit.status != "OK") return credit
            }
        }
        val amount = inventory[plan.query] ?: return RunResult("UNRESOLVED", reason = "UNKNOWN_QUERY_HOLDING")
        val result = artifactId("quantity", plan.query.toString(), amount.toString())
        trace.emit("SL2-STATE", "PRODUCED", listOf(source, sourceRefs.getValue(plan.query)).distinct(), result, "HYPOTHETICAL_BALANCE")
        return RunResult("OK", amount.toString(), evidence = listOf(result))
    }
}

/**
 * X11 FDA -> KVA-EBP -> MRX read-only diagnostic contract provider wired into the unified network.
 */
class DiagnosticHookProvider : MechanismProvider {
    override val providerId: String = "provider-diagnostic-hook"
    override val mechanismId: String = "FDA-X11"
    override val version: String = "oa-fusion-02-v1"
    override val supportedDomains: Set<String> = setOf("LOGIC")
    override val priority: Int = 30

    override fun discover(goal: CapabilityGoal, context: CapabilityExecutionContext): List<AcquiredCapability> {
        if (goal.operation != "x11_diagnose") return emptyList()
        val id = "fda.x11_diagnose"
        return listOf(
            AcquiredCapability(
                id = id,
                version = 1,
                providerId = providerId,
                mechanismId = mechanismId,
                contentHash = artifactId("cap", id, version, mechanismId).substringAfter(':'),
                purpose = "diagnose",
                domain = "LOGIC",
                contract = SemanticContract(output = SemanticSlot("plan", "String", "diagnostic_plan")),
                state = CapabilityLifecycleState.ACTIVE,
                origin = "x11_fda_ebp_mrx",
            ),
        )
    }

    override fun invoke(goal: CapabilityGoal, selected: AcquiredCapability, context: CapabilityExecutionContext): CapabilityInvocation {
        val start = System.nanoTime()
        val parts = goal.rawInput.trim().removePrefix("diagnose ").trim().split(' ').filter(String::isNotBlank)
        val stage = parts.getOrNull(0)?.uppercase() ?: "UNKNOWN"
        val observed = stage != "UNKNOWN"
        val locRef = artifactId("x11-network-obs", stage, observed.toString())
        context.emitTrace(FdaReference("FDA-X11", "CONSUMED", goal.upstreamArtifactRefs, reason = "DIAGNOSTIC_STAGE=$stage"))
        context.emitTrace(FdaReference("FDA-X11", "PRODUCED", goal.upstreamArtifactRefs, locRef, "stage=$stage"))
        val route = HistoricalEbp.route(stage, observed, false, false, false, refs = listOf(locRef))
        val routeRef = artifactId("x11-network-route", locRef, route.destination)
        context.emitTrace(FdaReference("KVA-EBP", "CONSUMED", listOf(locRef), reason = route.destination))
        context.emitTrace(FdaReference("KVA-EBP", "PRODUCED", listOf(locRef), routeRef, route.destination))
        val allowed = when (route.destination) {
            "TEACH_CANDIDATE_OR_CONTRACT" -> listOf("USE_OBSERVATION", "VERIFY_CONTRACT")
            "DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE" -> listOf("OBSERVE_STAGE", "VERIFY_CONTRACT")
            else -> listOf("OBSERVE_STAGE")
        }
        val plan = HistoricalLearning.replan(
            listOf(PlanningFeedback("OBSERVED_MISS", if (observed) "OBSERVED_FAILURE" else "UNKNOWN", 0, 0, 0, 0)),
            allowed, 1, setOf("USE_OBSERVATION"),
        )
        val planRef = artifactId("x11-network-plan", routeRef, plan.action, plan.reason)
        context.emitTrace(FdaReference("MRX-SEARCH", "CONSUMED", listOf(routeRef), reason = plan.action))
        context.emitTrace(FdaReference("MRX-SEARCH", "PRODUCED", listOf(routeRef), planRef, "PLAN_ONLY|${plan.reason}"))
        return CapabilityInvocation(
            invocationId = "${goal.requestId}/inv/FDA-X11",
            providerId = providerId,
            mechanismId = mechanismId,
            capabilityId = selected.id,
            capabilityVersion = selected.version,
            contentHash = selected.contentHash,
            status = "OK",
            value = "${route.destination}:${plan.action}",
            outputType = "String",
            outputRole = "diagnostic_plan",
            failureCode = CapabilityFailureCode.NONE,
            elapsedNanos = System.nanoTime() - start,
            consumedArtifactRefs = listOf(locRef, routeRef),
            producedArtifactRef = planRef,
            evidence = listOf(planRef),
        )
    }
}

class ChartCallCounter {
    private val total = java.util.concurrent.atomic.AtomicLong()
    private val onThread = ThreadLocal.withInitial { 0L }
    fun increment() {
        total.incrementAndGet()
        onThread.set(onThread.get() + 1)
    }
    fun total(): Long = total.get()
    fun onThread(): Long = onThread.get()
}

/**
 * Default core providers wired into pure Kotlin CLI and Spring DI.
 * Deliberately excludes GenericRangeNormalizationProvider so A2 proves host-only extensibility.
 */
object CoreCapabilityProviders {
    fun defaults(): List<MechanismProvider> = listOf(
        B0CapabilityProvider(),
        X09StatefulStrategyProvider(),
        IocDerivationProvider(),
        PgInductionProvider(),
        DmrvStrategyProvider(),
        SemanticLanguageProvider(),
        DiagnosticHookProvider(),
        FormalCalculationProvider(),
    )
}
