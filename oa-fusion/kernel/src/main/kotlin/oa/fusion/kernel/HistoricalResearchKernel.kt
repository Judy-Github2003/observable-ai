// Codex, 2026-12-04. Evaluate imported non-neural intervention, memory and strategy mechanisms on typed local inputs.
package oa.fusion.kernel

import java.util.Locale
import logic.capability.CapValue
import logic.capability.Expr
import logic.capability.sha256
import logic.e3.bmnv.BMNV01ReferenceStudent
import logic.e3.bmnv.BmnvConcept
import logic.e3.bmnv.BmnvExample
import logic.e3.bmnv.BmnvExpr
import logic.e3.bmnv.BmnvOp
import logic.e3.bmnv.BmnvReadPort
import logic.e3.bmnv.BmnvSensor
import logic.e3.bmnv.BmnvWrapper
import logic.e3.dmrv.DmrvAction
import logic.e3.dmrv.DmrvBinary
import logic.e3.dmrv.DmrvExample
import logic.e3.dmrv.DmrvExpr
import logic.e3.dmrv.DmrvFeedback
import logic.e3.dmrv.DmrvMetaPolicy
import logic.e3.dmrv.DmrvPublicTask
import logic.e3.dmrv.DmrvReferenceStudent
import logic.e3.gnjv.CausalVariable
import logic.e3.gnjv.GNJV01Student
import logic.e3.gnjv.GNJVIntervention
import logic.e3.gnjv.GNJVObservation
import logic.e3.gnjv.GNJVTrial

sealed interface ResearchRequest {
    val mechanism: String

    data class Causal(
        val baseline: GNJVObservation,
        val intervention: GNJVIntervention,
        val trials: List<GNJVTrial>,
    ) : ResearchRequest {
        override val mechanism = "GNJV-DO"
    }

    data class Synthesis(
        val probe: Int,
        val training: List<DmrvExample>,
        val strategy: Strategy,
        val feedback: List<DmrvFeedback> = emptyList(),
    ) : ResearchRequest {
        override val mechanism = "DMRV-SELECT"
    }

    sealed interface Strategy {
        data class Fixed(val action: DmrvAction) : Strategy
        data class Empirical(val contextual: Boolean) : Strategy
    }

    data class SensorCase(val readings: Map<BmnvSensor, Boolean>, val context: Boolean, val expected: Boolean)
    data class Reuse(
        val probe: Map<BmnvSensor, Boolean>,
        val context: Boolean,
        val source: List<SensorCase>,
        val target: List<SensorCase>,
        val memory: Boolean,
    ) : ResearchRequest {
        override val mechanism = "BMNV-MEM"
    }
}

data class ResearchResult(
    val result: FormalResult,
    val evidence: Map<String, String> = emptyMap(),
    val consumed: Set<String> = emptySet(),
    val sourceRefs: List<String> = emptyList(),
)

object HistoricalResearchKernel {
    private const val sourceCommit = "b9c1c820885a68ef0c29a8d9813219232841ac99"
    private val paths = mapOf(
        "GNJV-DO" to "gnjv/GNJV01Kernel.kt",
        "BMNV-MEM" to "bmnv/BMNV01Kernel.kt",
        "DMRV-SELECT" to "dmrv/DMRV01Kernel.kt",
    )

    fun run(mechanism: String, arguments: List<String>, disabled: Set<String> = emptySet()): ResearchResult {
        if (mechanism !in paths) return rejected("unknown_mechanism")
        if (arguments.size > 36 || arguments.sumOf { it.length.toLong() } > 8192) return rejected("research_input_budget")
        return try {
            evaluate(when (mechanism) {
                "GNJV-DO" -> parseCausal(arguments)
                "DMRV-SELECT" -> parseSynthesis(arguments)
                else -> parseReuse(arguments)
            }, disabled)
        } catch (_: IllegalArgumentException) {
            rejected("invalid_research_input")
        }
    }

    fun evaluate(request: ResearchRequest, disabled: Set<String> = emptySet()): ResearchResult {
        if (request.mechanism in disabled && !(request is ResearchRequest.Reuse && !request.memory)) {
            return ResearchResult(FormalResult("UNKNOWN", reason = "mechanism_disabled"), mapOf("route" to request.mechanism))
        }
        return when (request) {
            is ResearchRequest.Causal -> causal(request)
            is ResearchRequest.Synthesis -> synthesize(request, disabled)
            is ResearchRequest.Reuse -> reuse(request, disabled)
        }
    }

    private fun causal(request: ResearchRequest.Causal): ResearchResult {
        if (request.trials.size > 32 || request.baseline.x != request.baseline.y ||
            request.trials.any { it.initialObservation.x != it.initialObservation.y }
        ) return rejected("causal_scope_or_budget")
        val learner = GNJV01Student()
        val updates = request.trials.map(learner::update)
        val selected = learner.choose(request.baseline)
        val evidence = mapOf(
            "trials" to updates.size.toString(),
            "eliminated" to updates.sumOf { it.eliminated }.toString(),
            "surviving" to learner.hypotheses().size.toString(),
            "suggestion" to selected.intervention?.key.orEmpty(),
            "model" to learner.identified()?.structuralKey().orEmpty(),
        )
        val prediction = learner.predict(request.baseline, request.intervention)
        val reason = if (learner.hasConflict()) "evidence_conflict" else "surviving_graphs_disagree"
        return reached("GNJV-DO", if (prediction == null) FormalResult("UNKNOWN", reason = reason)
            else FormalResult("OK", encode(prediction)), evidence, if (prediction == null) emptySet() else setOf("GNJV-DO"))
    }

    private fun synthesize(request: ResearchRequest.Synthesis, disabled: Set<String>): ResearchResult {
        if (request.probe !in 0..15 || request.training.size !in 1..15 || request.feedback.size > 32 ||
            request.training.map { it.input }.distinct().size != request.training.size ||
            request.training.any { it.input == request.probe } ||
            request.feedback.any { !it.reward.isFinite() || it.reward !in -1.0..1.0 || it.context.length > 48 }
        ) return rejected("synthesis_scope_or_budget")
        val public = DmrvPublicTask("oa-synthesis", request.training)
        val learner = DmrvReferenceStudent()
        val diagnostics = learner.diagnose(public)
        val context = diagnostics.context()
        val choice = when (val strategy = request.strategy) {
            is ResearchRequest.Strategy.Fixed -> strategy.action to "provided_action"
            is ResearchRequest.Strategy.Empirical -> {
                val policy = DmrvMetaPolicy()
                request.feedback.forEach(policy::observe)
                val selected = policy.choose(context, strategy.contextual)
                selected.action to selected.rationale
            }
        }
        val synthesis = learner.synthesize(public, choice.first)
        val evidence = mapOf(
            "context" to context, "action" to choice.first.name, "policy" to choice.second,
            "candidate_count" to synthesis.candidatesEvaluated.toString(), "remaining" to synthesis.consistentCandidates.toString(),
            "classes" to synthesis.behaviorClasses.toString(), "program" to synthesis.expr?.encode().orEmpty(),
            "holdout_input" to request.probe.toString(),
        )
        val program = synthesis.expr
        if (program == null) return reached("DMRV-SELECT", FormalResult("UNKNOWN", reason = "no_identified_program"), evidence)
        if (b0Disabled(disabled)) return reached("DMRV-SELECT", FormalResult("UNKNOWN", reason = "consumer_disabled"), evidence)
        val executed = FormalKernel.evaluateBoolean(program.toB0(request.probe))
        return reached("DMRV-SELECT", executed, evidence, setOf("DMRV-SELECT") + executed.mechanisms)
    }

    private fun reuse(request: ResearchRequest.Reuse, disabled: Set<String>): ResearchResult {
        if (request.source.size > 16 || request.target.size !in 1..16 ||
            request.probe.keys != BmnvSensor.entries.toSet() ||
            (request.source + request.target).any { it.readings.keys != request.probe.keys } ||
            request.target.any { it.readings == request.probe && it.context == request.context } ||
            request.target.distinctBy { it.readings to it.context }.size != request.target.size
        ) return rejected("reuse_scope_or_budget")
        val student = BMNV01ReferenceStudent()
        val (targetExamples, targetPort) = sensorRows(request.target, "target")
        val evidence = linkedMapOf<String, String>()
        val expression: BmnvExpr
        val wrapper: BmnvWrapper
        if (request.memory) {
            val (sourceExamples, sourcePort) = sensorRows(request.source, "source")
            val acquired = student.learnA(sourceExamples, sourcePort, maxMeasurements = 48)
            evidence["source_observations"] = acquired.measurements.toString()
            evidence["source_candidates"] = acquired.candidatesEvaluated.toString()
            val concept = acquired.concept ?: return reached("BMNV-MEM", FormalResult("UNKNOWN", reason = acquired.status.name), evidence)
            val encoded = concept.encode()
            // The second learner consumes the verified wire form as its only source-program input.
            val memo = BmnvConcept.decode(encoded)
            evidence["memo_hash"] = sha256(encoded)
            val reuse = student.learnB(targetExamples, targetPort, memo, maxMeasurements = 48)
            evidence["target_measurements"] = reuse.measurements.toString()
            evidence["target_candidates"] = reuse.candidatesEvaluated.toString()
            evidence["route"] = "memory"
            val rule = reuse.rule ?: return reached("BMNV-MEM", FormalResult("UNKNOWN", reason = reuse.status.name), evidence, setOf("BMNV-MEM"))
            expression = rule.concept.expression
            wrapper = rule.wrapper
        } else {
            val scratch = student.learnBFromScratch(targetExamples, targetPort, maxMeasurements = 48)
            evidence["target_measurements"] = scratch.measurements.toString()
            evidence["target_candidates"] = scratch.candidatesEvaluated.toString()
            evidence["route"] = "scratch"
            expression = scratch.expr ?: return reached("BMNV-MEM", FormalResult("UNKNOWN", reason = "scratch_underidentified"), evidence)
            wrapper = requireNotNull(scratch.wrapper)
        }
        val route = if (request.memory) "BMNV-MEM" else "BMNV-SCRATCH"
        if (b0Disabled(disabled)) return reached("BMNV-MEM", FormalResult("UNKNOWN", reason = "consumer_disabled"), evidence)
        val value = expression.toB0(request.probe).withWrapper(wrapper, truth(request.context))
        val executed = FormalKernel.evaluateBoolean(value)
        return reached("BMNV-MEM", executed, evidence, setOf(route) + executed.mechanisms)
    }

    private fun sensorRows(values: List<ResearchRequest.SensorCase>, prefix: String): Pair<List<BmnvExample>, BmnvReadPort> {
        val identified = values.mapIndexed { index, data -> (prefix + "-" + index.toString()) to data }.toMap()
        val examples = identified.map { (id, data) -> BmnvExample(id, data.context, data.expected) }
        val port = object : BmnvReadPort {
            override fun read(objectId: String, sensor: BmnvSensor) = identified.getValue(objectId).readings.getValue(sensor)
        }
        return examples to port
    }

    private fun b0Disabled(disabled: Set<String>) = "B0-IR" in disabled || "B0-INTERPRET" in disabled

    private fun reached(
        id: String, outcome: FormalResult, evidence: Map<String, String>, consumed: Set<String> = emptySet(),
    ): ResearchResult {
        val actualRoute = if (id == "BMNV-MEM" && evidence["route"] == "scratch") "BMNV-SCRATCH" else id
        return ResearchResult(outcome.copy(mechanisms = outcome.mechanisms + actualRoute), evidence, consumed,
            listOf(sourceCommit + ":src/main/kotlin/logic/e3/" + paths.getValue(id)))
    }

    private fun rejected(reason: String) = ResearchResult(FormalResult("REJECTED", reason = reason))

    private fun parseCausal(args: List<String>): ResearchRequest.Causal {
        require(args.size in 2..34)
        val histories = args.drop(2).map { token ->
            val components = token.split('/')
            require(components.size == 3)
            GNJVTrial(observation(components[0]), intervention(components[1]), observation(components[2]))
        }
        return ResearchRequest.Causal(observation(args[0]), intervention(args[1]), histories)
    }

    private fun observation(raw: String): GNJVObservation {
        require(raw.length == 2)
        return GNJVObservation(bit(raw[0].toString()), bit(raw[1].toString()))
    }

    private fun encode(value: GNJVObservation): String = (if (value.x) "1" else "0") + (if (value.y) "1" else "0")

    private fun intervention(raw: String): GNJVIntervention {
        val components = raw.split('=')
        require(components.size == 2)
        return GNJVIntervention(CausalVariable.valueOf(components[0].uppercase(Locale.ROOT)), bit(components[1]))
    }

    private fun parseSynthesis(args: List<String>): ResearchRequest.Synthesis {
        require(args.size in 3..35)
        val rows = args[1].split(',').map { row ->
            val pair = row.split(':')
            require(pair.size == 2)
            DmrvExample(pair[0].toInt(), bit(pair[1]))
        }
        val strategy = when (val mode = args[2].uppercase(Locale.ROOT)) {
            "CONTEXT" -> ResearchRequest.Strategy.Empirical(true)
            "GLOBAL" -> ResearchRequest.Strategy.Empirical(false)
            else -> ResearchRequest.Strategy.Fixed(DmrvAction.valueOf(mode))
        }
        val feedback = args.drop(3).map { row ->
            val data = row.split('|')
            require(data.size == 3)
            DmrvFeedback(data[0], DmrvAction.valueOf(data[1].uppercase(Locale.ROOT)), data[2].toDouble())
        }
        require(strategy is ResearchRequest.Strategy.Empirical || feedback.isEmpty())
        return ResearchRequest.Synthesis(args[0].toInt(), rows, strategy, feedback)
    }

    private fun parseReuse(args: List<String>): ResearchRequest.Reuse {
        require(args.size in 3..4)
        val probe = args[0].split(':')
        require(probe.size == 2)
        fun rows(arg: String): List<ResearchRequest.SensorCase> = if (arg.isEmpty()) emptyList() else arg.split(',').map { row ->
            val parts = row.split(':')
            require(parts.size == 3)
            ResearchRequest.SensorCase(readings(parts[0]), bit(parts[1]), bit(parts[2]))
        }
        val mode = args.getOrElse(3) { "MEMORY" }.uppercase(Locale.ROOT)
        require(mode == "MEMORY" || mode == "SCRATCH")
        return ResearchRequest.Reuse(readings(probe[0]), bit(probe[1]), rows(args[1]), rows(args[2]), mode == "MEMORY")
    }

    private fun readings(code: String): Map<BmnvSensor, Boolean> {
        require(code.length == 3)
        return BmnvSensor.entries.associateWith { bit(code[it.ordinal].toString()) }
    }

    private fun bit(value: String) = when (value) {
        "1" -> true
        "0" -> false
        else -> throw IllegalArgumentException("bit")
    }

    private fun truth(value: Boolean): Expr = Expr.Const(CapValue.Bool(value))

    private fun DmrvExpr.toB0(input: Int): Expr {
        fun operand(n: Int) = truth(input and (1 shl n) != 0)
        return when (this) {
            is DmrvExpr.Literal -> if (invert) Expr.Not(operand(index)) else operand(index)
            is DmrvExpr.Pair -> pair(op.name, operand(left), operand(right))
            is DmrvExpr.Parity3 -> {
                val value = pair("XOR", pair("XOR", operand(a), operand(b)), operand(c))
                if (invert) Expr.Not(value) else value
            }
            is DmrvExpr.Mux -> Expr.If(operand(selector), operand(ifTrue), operand(ifFalse))
        }
    }

    private fun BmnvExpr.toB0(values: Map<BmnvSensor, Boolean>): Expr {
        val left = truth(values.getValue(first))
        return when (op) {
            BmnvOp.ID -> left
            BmnvOp.NOT -> Expr.Not(left)
            else -> pair(op.name, left, truth(values.getValue(requireNotNull(second))))
        }
    }

    private fun pair(op: String, left: Expr, right: Expr): Expr = when (op) {
        DmrvBinary.AND.name -> Expr.And(left, right)
        DmrvBinary.OR.name -> Expr.Or(left, right)
        DmrvBinary.XOR.name -> Expr.Not(Expr.Eq(left, right))
        DmrvBinary.XNOR.name -> Expr.Eq(left, right)
        DmrvBinary.NAND.name -> Expr.Not(Expr.And(left, right))
        DmrvBinary.NOR.name -> Expr.Not(Expr.Or(left, right))
        else -> error("unreachable operator")
    }

    private fun Expr.withWrapper(wrapper: BmnvWrapper, context: Expr): Expr = when (wrapper) {
        BmnvWrapper.DIRECT -> this
        BmnvWrapper.NOT -> Expr.Not(this)
        BmnvWrapper.AND_CONTEXT -> Expr.And(this, context)
        BmnvWrapper.OR_CONTEXT -> Expr.Or(this, context)
        BmnvWrapper.XOR_CONTEXT -> Expr.Not(Expr.Eq(this, context))
        BmnvWrapper.XNOR_CONTEXT -> Expr.Eq(this, context)
    }
}

