// Codex, 2026-12-04. Connect exact arithmetic and the imported B0 typed evaluator to the JVM entry points.
package oa.fusion.kernel

import java.math.BigDecimal
import java.util.Locale
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityInterpreter
import logic.capability.EvalBudget
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.InMemoryResolver

data class FormalResult(
    val status: String,
    val value: String = "",
    val reason: String = "",
    val unit: String = "",
    val mechanisms: Set<String> = emptySet(),
    val capabilityHash: String = "",
)

object FormalKernel {
    private val number = Regex("[+-]?(?:[0-9]+(?:\\.[0-9]+)?|\\.[0-9]+)")
    private val evaluator = CapabilityInterpreter(InMemoryResolver())
    private val b0Mechanisms = setOf("B0-IR", "B0-INTERPRET")
    private const val maxNumberChars = 512

    fun math(
        operation: String,
        left: String,
        right: String,
        leftUnit: String = "",
        rightUnit: String = leftUnit,
        onOperation: (String) -> Unit = {},
    ): FormalResult = guarded {
        if (leftUnit.length > 32 || rightUnit.length > 32) reject("invalid_unit")
        if (operation in setOf("+", "-", "=", "==", "EQ") && leftUnit != rightUnit) reject("unit_mismatch")
        if (operation == "/" && rightUnit.isNotEmpty() && leftUnit != rightUnit) reject("unit_mismatch")
        val a = exact(left)
        val b = exact(right)
        if (operation in setOf("=", "==", "EQ")) {
            onOperation("EXACT-ARITH")
            onOperation("B0-IR")
            onOperation("B0-INTERPRET")
            val comparison = evaluator.execute(
                CapabilityDefinition("math-equality", 1, emptyMap(), CapType.Bool3, Expr.Eq(const(a), const(b))),
                emptyMap(),
            )
            return@guarded wire(comparison, b0Mechanisms + "EXACT-ARITH")
        }
        val unit = when (operation) {
            "*" -> listOf(leftUnit, rightUnit).filter(String::isNotEmpty).joinToString("*")
            "/" -> if (rightUnit == leftUnit) "" else leftUnit
            else -> leftUnit
        }
        onOperation("EXACT-ARITH")
        FormalResult("OK", display(arithmetic(operation, a, b)), unit = unit, mechanisms = setOf("EXACT-ARITH"))
    }

    fun logic(expression: String, onOperation: (String) -> Unit = {}): FormalResult = expression(expression, true, onOperation)

    fun logic(operation: String, operands: List<String>): FormalResult {
        val operator = operation.uppercase(Locale.ROOT)
        val n = when (operator) {
            "NOT" -> 1
            "AND", "OR", "EQ", "==" -> 2
            "IF" -> 3
            else -> return FormalResult("REJECTED", reason = "invalid_operation")
        }
        if (operands.size != n) return FormalResult("REJECTED", reason = "input_argument_mismatch")
        return guarded {
            val argValues = operands.map { value ->
                when (value.lowercase(Locale.ROOT)) {
                    "true" -> EvalResult.Known(CapValue.Bool(true))
                    "false" -> EvalResult.Known(CapValue.Bool(false))
                    "unknown" -> EvalResult.Unknown("unknown_input")
                    else -> reject("invalid_truth_value")
                }
            }
            wire(boolOp(operator, argValues), b0Mechanisms)
        }
    }

    fun code(program: String, onOperation: (String) -> Unit = {}): FormalResult = expression(program, false, onOperation)

    internal fun evaluateBoolean(body: Expr): FormalResult = wire(
        evaluator.execute(CapabilityDefinition("research-boolean", 1, emptyMap(), CapType.Bool3, body), emptyMap(), EvalBudget(512)),
        b0Mechanisms,
    )

    private fun expression(source: String, truthRequired: Boolean, onOperation: (String) -> Unit): FormalResult = guarded {
        val tree = Parser(source).parse()
        val shape = shape(tree, emptyMap())
        if (truthRequired && shape.type != Kind.TRUTH) reject("expected_truth")
        if (!shape.arithmetic) {
            onOperation("B0-IR")
            val program = CapabilityDefinition(
                "formal-expression", 1, mapOf(unknownInput to CapType.Bool3), shape.type.b0, lower(tree),
            )
            onOperation("B0-INTERPRET")
            wire(evaluator.execute(program, mapOf(unknownInput to EvalResult.Unknown("unknown_input")), EvalBudget(512)), b0Mechanisms)
        } else {
            val execution = NumericProgram(onOperation)
            val value = execution.run(tree)
            when (value) {
                is Value.Truth -> wire(value.result, execution.mechanisms)
                is Value.Number -> FormalResult("OK", display(value.value), mechanisms = execution.mechanisms)
                is Value.UnknownNumber -> FormalResult("UNKNOWN", reason = value.reason, mechanisms = execution.mechanisms)
            }
        }
    }

    private class NumericProgram(private val onOperation: (String) -> Unit) {
        private var steps = 0
        private val consumed = linkedSetOf<String>()
        val mechanisms: Set<String> get() = consumed.toSet()

        fun run(node: Node): Value = evaluate(node, emptyMap())

        private fun evaluate(node: Node, locals: Map<String, Value>): Value {
            if (++steps > 512) limit("execution_budget")
            fun child(tree: Node) = evaluate(tree, locals)
            return when (node) {
                is Node.Number -> Value.Number(node.value)
                is Node.Truth -> Value.Truth(node.value)
                is Node.Local -> locals.getValue(node.name)
                is Node.Not -> truth("NOT", child(node.body))
                is Node.Binding -> evaluate(node.body, locals + (node.name to child(node.value)))
                is Node.Conditional -> when (val condition = known(child(node.condition))) {
                    true -> child(node.yes)
                    false -> child(node.no)
                    null -> if (shape(node.yes, locals.mapValues { (_, value) -> value.kind }).type == Kind.TRUTH) {
                        Value.Truth(EvalResult.Unknown("condition_unknown"))
                    } else {
                        Value.UnknownNumber("condition_unknown")
                    }
                }
                is Node.Binary -> {
                    val left = child(node.left)
                    when (node.op) {
                        "AND", "OR" -> {
                            if (known(left) == (node.op == "OR")) left
                            else truth(node.op, left, child(node.right))
                        }
                        "==" -> when (left) {
                            is Value.Truth -> truth("EQ", left, child(node.right))
                            is Value.Number -> when (val right = child(node.right)) {
                                is Value.Number -> {
                                    onOperation("EXACT-ARITH")
                                    consumed += "EXACT-ARITH"
                                    truth("EQ", Value.Truth(EvalResult.Known(const(left.value).value)), Value.Truth(EvalResult.Known(const(right.value).value)))
                                }
                                is Value.UnknownNumber -> Value.Truth(EvalResult.Unknown(right.reason))
                                is Value.Truth -> reject("invalid_operand")
                            }
                            is Value.UnknownNumber -> Value.Truth(EvalResult.Unknown(left.reason))
                        }
                        else -> {
                            val right = child(node.right)
                            if (left is Value.UnknownNumber) left
                            else if (right is Value.UnknownNumber) right
                            else {
                                onOperation("EXACT-ARITH")
                                consumed += "EXACT-ARITH"
                                Value.Number(arithmetic(node.op, (left as Value.Number).value, (right as Value.Number).value))
                            }
                        }
                    }
                }
            }
        }

        private fun truth(op: String, vararg args: Value): Value.Truth {
            consumed += b0Mechanisms
            onOperation("B0-IR")
            onOperation("B0-INTERPRET")
            return Value.Truth(boolOp(op, args.map { (it as Value.Truth).result }))
        }
    }

    private fun known(value: Value): Boolean? =
        ((value as Value.Truth).result as? EvalResult.Known)?.value.let { (it as? CapValue.Bool)?.value }

    private fun boolOp(operation: String, values: List<EvalResult>): EvalResult {
        val inputs = values.mapIndexed { i, value ->
            "p$i" to if ((value as? EvalResult.Known)?.value is CapValue.Str) CapType.Str else CapType.Bool3
        }.toMap()
        val symbols = inputs.map { (key, type) -> Expr.Arg(key, type) }
        val expr = when (operation) {
            "AND" -> Expr.And(symbols[0], symbols[1])
            "OR" -> Expr.Or(symbols[0], symbols[1])
            "NOT" -> Expr.Not(symbols[0])
            "EQ", "==" -> Expr.Eq(symbols[0], symbols[1])
            "IF" -> Expr.If(symbols[0], symbols[1], symbols[2])
            else -> reject("invalid_operation")
        }
        return evaluator.execute(
            CapabilityDefinition("formal-$operation", 1, inputs, CapType.Bool3, expr),
            values.mapIndexed { i, value -> "p$i" to value }.toMap(),
        )
    }

    private enum class Kind(val b0: CapType) { TRUTH(CapType.Bool3), NUMBER(CapType.Str) }

    private data class Shape(val type: Kind, val arithmetic: Boolean = false)

    private fun shape(node: Node, locals: Map<String, Kind>): Shape = when (node) {
        is Node.Number -> Shape(Kind.NUMBER)
        is Node.Truth -> Shape(Kind.TRUTH)
        is Node.Local -> Shape(locals[node.name] ?: reject("unbound_local"))
        is Node.Not -> shape(node.body, locals).also { if (it.type != Kind.TRUTH) reject("expected_truth") }
        is Node.Binding -> {
            val a = shape(node.value, locals)
            val b = shape(node.body, locals + (node.name to a.type))
            Shape(b.type, a.arithmetic || b.arithmetic)
        }
        is Node.Conditional -> {
            val condition = shape(node.condition, locals)
            val yes = shape(node.yes, locals)
            val no = shape(node.no, locals)
            if (condition.type != Kind.TRUTH || yes.type != no.type) reject("conditional_type_mismatch")
            Shape(yes.type, condition.arithmetic || yes.arithmetic || no.arithmetic)
        }
        is Node.Binary -> {
            val a = shape(node.left, locals)
            val b = shape(node.right, locals)
            if (a.type != b.type) reject("operand_type_mismatch")
            when (node.op) {
                "==" -> Shape(Kind.TRUTH, a.arithmetic || b.arithmetic)
                "AND", "OR" -> {
                    if (a.type != Kind.TRUTH) reject("expected_truth")
                    Shape(Kind.TRUTH, a.arithmetic || b.arithmetic)
                }
                else -> {
                    if (a.type != Kind.NUMBER) reject("expected_number")
                    Shape(Kind.NUMBER, true)
                }
            }
        }
    }

    private const val unknownInput = "__oa_unknown"

    private fun lower(node: Node): Expr = when (node) {
        is Node.Number -> const(node.value)
        is Node.Truth -> if (node.value is EvalResult.Known) Expr.Const(node.value.value) else Expr.Arg(unknownInput, CapType.Bool3)
        is Node.Local -> Expr.Ref(node.name)
        is Node.Not -> Expr.Not(lower(node.body))
        is Node.Binding -> Expr.Let(node.name, lower(node.value), lower(node.body))
        is Node.Conditional -> Expr.If(lower(node.condition), lower(node.yes), lower(node.no))
        is Node.Binary -> {
            val left = lower(node.left)
            val right = lower(node.right)
            when (node.op) {
                "AND" -> Expr.And(left, right)
                "OR" -> Expr.Or(left, right)
                "==" -> Expr.Eq(left, right)
                else -> reject("unlowered_arithmetic")
            }
        }
    }

    private fun const(value: BigDecimal) = Expr.Const(CapValue.Str(display(value)))

    private fun exact(text: String): BigDecimal {
        if (text.length > maxNumberChars) limit("number_limit")
        if (!number.matches(text)) reject("invalid_number")
        return text.toBigDecimal()
    }

    private fun display(value: BigDecimal): String {
        val normalized = value.stripTrailingZeros()
        if (normalized.precision() > maxNumberChars || kotlin.math.abs(normalized.scale()) > maxNumberChars) {
            limit("number_limit")
        }
        return normalized.toPlainString()
    }

    private fun arithmetic(op: String, a: BigDecimal, b: BigDecimal): BigDecimal {
        val result = when (op) {
            "+" -> a.add(b)
            "-" -> a.subtract(b)
            "*" -> a.multiply(b)
            "/" -> {
                if (b.signum() == 0) reject("division_by_zero")
                try {
                    a.divide(b)
                } catch (_: ArithmeticException) {
                    reject("non_terminating_decimal")
                }
            }
            else -> reject("invalid_operation")
        }
        // Bound intermediate results at every calculation so a nested input cannot allocate an unbounded numeral.
        display(result)
        return result
    }

    internal fun wire(result: EvalResult, mechanisms: Set<String> = emptySet()): FormalResult {
        return when (result) {
        is EvalResult.Known -> FormalResult(
            "OK", when (val value = result.value) {
                is CapValue.Bool -> value.value.toString()
                is CapValue.Str -> value.value
                is CapValue.I64 -> value.value.toString()
                is CapValue.Rec -> return FormalResult("REJECTED", reason = "unexpected_record_result")
            },
            mechanisms = mechanisms,
        )
        is EvalResult.Unknown -> FormalResult("UNKNOWN", reason = result.reason, mechanisms = mechanisms)
        is EvalResult.Error -> FormalResult(
            if (result.code == "resource_limit") "RESOURCE_LIMIT" else "REJECTED", reason = result.code, mechanisms = mechanisms,
        )
    }

    }

    private class Failure(val status: String, val reason: String) : RuntimeException(reason)

    private fun reject(reason: String): Nothing = throw Failure("REJECTED", reason)
    private fun limit(reason: String): Nothing = throw Failure("RESOURCE_LIMIT", reason)
    private inline fun guarded(block: () -> FormalResult): FormalResult = try {
        block()
    } catch (failure: Failure) {
        FormalResult(failure.status, reason = failure.reason)
    }

    private sealed interface Value {
        val kind: Kind
        data class Number(val value: BigDecimal) : Value { override val kind = Kind.NUMBER }
        data class UnknownNumber(val reason: String) : Value { override val kind = Kind.NUMBER }
        data class Truth(val result: EvalResult) : Value { override val kind = Kind.TRUTH }
    }

    private sealed interface Node {
        data class Number(val value: BigDecimal) : Node
        data class Truth(val value: EvalResult) : Node
        data class Local(val name: String) : Node
        data class Not(val body: Node) : Node
        data class Binding(val name: String, val value: Node, val body: Node) : Node
        data class Conditional(val condition: Node, val yes: Node, val no: Node) : Node
        data class Binary(val op: String, val left: Node, val right: Node) : Node
    }

    private val identifier = Regex("[A-Za-z_][A-Za-z_0-9]{0,63}")
    private val tokenPattern = Regex("[A-Za-z_][A-Za-z_0-9]*|[0-9]+(?:\\.[0-9]+)?|\\.[0-9]+|==|[()+*/=\\-]")
    private val levels = mapOf("OR" to 1, "AND" to 2, "==" to 3, "+" to 4, "-" to 4, "*" to 5, "/" to 5)
    private val reserved = setOf("LET", "IN", "IF", "THEN", "ELSE", "TRUE", "FALSE", "UNKNOWN", "NOT", "AND", "OR")

    private class Parser(source: String) {
        private val tokens: List<String>
        private var position = 0
        private var nodes = 0

        init {
            if (source.length > 4096) limit("source_limit")
            val collected = mutableListOf<String>()
            var offset = 0
            while (offset < source.length) {
                if (source[offset].isWhitespace()) {
                    offset++
                    continue
                }
                val token = tokenPattern.matchAt(source, offset) ?: reject("invalid_token")
                collected += token.value
                if (collected.size > 256) limit("token_limit")
                offset = token.range.last + 1
            }
            tokens = collected
        }

        fun parse(): Node {
            val result = expression(0, 0)
            if (position != tokens.size) reject("trailing_tokens")
            return result
        }

        private fun keyword(token: String?) = token?.uppercase(Locale.ROOT)
        private fun peek() = keyword(tokens.getOrNull(position))
        private fun next(): String = tokens.getOrNull(position++) ?: reject("incomplete_expression")

        private fun requireToken(expected: String) {
            if (keyword(next()) != expected) reject("expected_" + expected.lowercase(Locale.ROOT))
        }

        private fun expression(minLevel: Int, depth: Int): Node {
            if (depth > 48 || ++nodes > 256) limit("expression_budget")
            var left = prefix(next(), depth + 1)
            while (true) {
                val operator = peek() ?: break
                val level = levels[operator] ?: break
                if (level < minLevel) break
                next()
                left = Node.Binary(operator, left, expression(level + 1, depth + 1))
            }
            return left
        }

        private fun prefix(raw: String, depth: Int): Node = when (val token = keyword(raw)) {
            "(" -> expression(0, depth).also { requireToken(")") }
            "-" -> Node.Binary("-", Node.Number(BigDecimal.ZERO), expression(6, depth))
            "NOT" -> Node.Not(expression(6, depth))
            "TRUE", "FALSE" -> Node.Truth(EvalResult.Known(CapValue.Bool(token == "TRUE")))
            "UNKNOWN" -> Node.Truth(EvalResult.Unknown("unknown_input"))
            "IF" -> {
                val condition = expression(0, depth)
                requireToken("THEN")
                val yes = expression(0, depth)
                requireToken("ELSE")
                Node.Conditional(condition, yes, expression(0, depth))
            }
            "LET" -> {
                val name = next()
                if (!identifier.matches(name) || keyword(name) in reserved || name == unknownInput) reject("invalid_binding")
                requireToken("=")
                val value = expression(0, depth)
                requireToken("IN")
                Node.Binding(name, value, expression(0, depth))
            }
            else -> when {
                number.matches(raw) -> Node.Number(exact(raw))
                identifier.matches(raw) && token !in reserved && raw != unknownInput -> Node.Local(raw)
                else -> reject("invalid_expression")
            }
        }
    }
}

