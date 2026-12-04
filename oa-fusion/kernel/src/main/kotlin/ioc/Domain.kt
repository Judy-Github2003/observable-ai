// Codex, 2026-11-30. Independently executable Kotlin semantic objects.
package ioc

import java.math.BigDecimal
import java.math.MathContext
import java.math.RoundingMode

typealias Row = Map<String, Any?>
val precision = MathContext(34, RoundingMode.HALF_EVEN)
private val pi = BigDecimal("3.141592653589793238462643383279502884")

@Suppress("UNCHECKED_CAST")
fun Any?.row(): Row = this as? Map<String, Any?> ?: emptyMap()
@Suppress("UNCHECKED_CAST")
fun Any?.items(): List<Any?> = this as? List<Any?> ?: emptyList()
fun Row.string(key: String, default: String = "") = get(key)?.toString() ?: default
fun Row.decimal(key: String) = get(key)?.toString()?.toBigDecimalOrNull()
    ?: throw Failure("TYPE_MISMATCH", "$key is not a decimal")
fun serializeNumber(value: BigDecimal): String = value.stripTrailingZeros().toPlainString()

data class Goal(val concept: String, val entity: String, val others: List<String> = emptyList()) {
    fun row(): Row = mapOf("concept" to concept, "entity" to entity, "others" to others)
    companion object {
        fun from(value: Row) = Goal(value.string("concept"), value.string("entity"),
            value["others"].items().map { it.toString() })
    }
}

data class Result(val target: Goal, val value: Any?, val unit: String?) {
    fun row(): Row = mapOf("concept" to target.concept, "entity" to target.entity,
        "value" to if (value is BigDecimal) serializeNumber(value) else value, "unit" to unit)
    fun numeric() = value as? BigDecimal ?: throw Failure("TYPE_MISMATCH", "Expected decimal result")
}
class Failure(val status: String, message: String) : RuntimeException(message)

interface Ability {
    val id: String
    val version: String get() = "v1"
    val lifetime: String get() = "singleton"
}
interface UnitKnowledge : Ability {
    val unitName: String
    val centimeters: BigDecimal
}
class Meter : UnitKnowledge {
    override val id = "unit.m"; override val unitName = "m"
    override val centimeters = BigDecimal("100")
}
class Centimeter : UnitKnowledge {
    override val id = "unit.cm"; override val unitName = "cm"
    override val centimeters = BigDecimal.ONE
}
class Millimeter : UnitKnowledge {
    override val id = "unit.mm"; override val unitName = "mm"
    override val centimeters = BigDecimal("0.1")
}
class Geshi250 : UnitKnowledge {
    override val id = "unit.geshi"; override val unitName = "geshi"
    override val centimeters = BigDecimal("250")
}
class Geshi400 : UnitKnowledge {
    override val id = "unit.geshi"; override val unitName = "geshi"
    override val version = "v2"
    override val centimeters = BigDecimal("400")
}

sealed class QuantityConcept(val concept: String, val unit: String, private val minInclusive: Boolean) : Ability {
    final override val id = "concept." + concept.lowercase()
    fun validates(quantity: BigDecimal): Boolean =
        quantity.signum() > 0 || minInclusive && quantity.signum() == 0
}
class Mass : QuantityConcept("Mass", "kg", true)
class Volume : QuantityConcept("Volume", "m3", false)
class Length : QuantityConcept("Length", "m", false)
class Width : QuantityConcept("Width", "m", false)
class Height : QuantityConcept("Height", "m", false)
class Radius : QuantityConcept("Radius", "m", false)
class DensityConcept : QuantityConcept("Density", "kg/m3", true)
sealed class ShapeSense(val label: String) : Ability {
    final override val id = "sense.shape." + label
    fun matches(value: String): Boolean = label == value
}
class CuboidIdentity : ShapeSense("cuboid")
class CylinderIdentity : ShapeSense("cylinder")
class LoanObligation : Ability {
    override val id = "concept.loan_obligation"
    fun returnRequired() = true
}
class GiftOwnership : Ability {
    override val id = "concept.gift_ownership"
    fun ownershipTransfers() = true
}
sealed class SearchStrategy(val name: String, val activates: Boolean = false, val retries: Boolean = false) : Ability {
    final override val id = "strategy." + name.lowercase()
    open fun layers(maximum: Int): IntRange = maximum..maximum
}
class ExactProvider : SearchStrategy("R0") {
    override fun layers(maximum: Int): IntRange = minOf(1, maximum)..minOf(1, maximum)
}
class BoundedBreadth : SearchStrategy("R1") {
    override fun layers(maximum: Int): IntRange = 0..maximum
}
class BackwardGoal : SearchStrategy("R2")
class BidirectionalGoal : SearchStrategy("R3", activates = true)
class LocalRetry : SearchStrategy("R4", activates = true, retries = true)

abstract class Method(final override val id: String, val output: String, val cost: Int) : Ability {
    open val flag: String? = null
    open val expectedShape: String? = null
    open val permission: String = "read"
    abstract fun requirements(goal: Goal): List<Goal>
    abstract fun invoke(goal: Goal, inputs: List<Result>): Result
    open fun validateGoal(goal: Goal) = Unit
    fun applicable(goal: Goal, request: Row): Boolean =
        flag?.let { request["entities"].row()[goal.entity].row()[it] == true } ?: true
    fun preflight(goal: Goal, request: Row): Failure? {
        validateGoal(goal)
        val granted = if ("permissions" in request) request["permissions"].items() else listOf("read")
        if (permission !in granted) return Failure("PERMISSION_DENIED", "$id requires $permission")
        val shape = request["entities"].row()[goal.entity].row().string("shape")
        if (expectedShape != null && shape != expectedShape) {
            return Failure("PRECONDITION_FAILED", "$id requires shape $expectedShape, saw '$shape'")
        }
        return null
    }
}

class Density : Method("method.density", "Density", 2) {
    override fun requirements(goal: Goal) = listOf(Goal("Mass", goal.entity), Goal("Volume", goal.entity))
    override fun invoke(goal: Goal, inputs: List<Result>) =
        Result(goal, inputs[0].numeric().divide(inputs[1].numeric(), precision), "kg/m3")
}
fun edges(goal: Goal) = listOf("Length", "Width", "Height").map { Goal(it, goal.entity) }
fun rectangularVolume(goal: Goal, inputs: List<Result>) =
    Result(goal, inputs.map { it.numeric() }.reduce(BigDecimal::multiply), "m3")

class CuboidVolume : Method("method.cuboid_volume", "Volume", 2) {
    override val expectedShape = CuboidIdentity().label
    override fun requirements(goal: Goal) = edges(goal)
    override fun invoke(goal: Goal, inputs: List<Result>) = rectangularVolume(goal, inputs)
}
class CylinderVolume : Method("method.cylinder_volume", "Volume", 2) {
    override val expectedShape = CylinderIdentity().label
    override fun requirements(goal: Goal) = listOf(Goal("Radius", goal.entity), Goal("Height", goal.entity))
    override fun invoke(goal: Goal, inputs: List<Result>): Result {
        val radius = inputs[0].numeric()
        return Result(goal, radius.pow(2, precision).multiply(inputs[1].numeric(), precision)
            .multiply(pi, precision), "m3")
    }
}
class AlternateVolume : Method("method.alternate_volume", "Volume", 2) {
    override val flag = "alternate_volume"
    override val expectedShape = "cuboid"
    override fun requirements(goal: Goal) = edges(goal)
    override fun invoke(goal: Goal, inputs: List<Result>) = rectangularVolume(goal, inputs)
}
class FaultyVolume : Method("method.faulty_volume", "Volume", 1) {
    override val flag = "faulty_volume"
    override fun requirements(goal: Goal) = edges(goal)
    override fun invoke(goal: Goal, inputs: List<Result>): Result =
        throw Failure("INTERNAL_ERROR", "$id controlled execution failure")
}
class RestrictedVolume : Method("method.restricted_volume", "Volume", 1) {
    override val flag = "restricted_volume"
    override val permission = "restricted"
    override fun requirements(goal: Goal) = edges(goal)
    override fun invoke(goal: Goal, inputs: List<Result>) = rectangularVolume(goal, inputs)
}
class CyclicVolume : Method("method.cyclic_volume", "Volume", 1) {
    override val flag = "cyclic_volume"
    override fun requirements(goal: Goal) = listOf(goal)
    override fun invoke(goal: Goal, inputs: List<Result>): Result = inputs.single()
}
class DensityComparison : Method("method.density_comparison", "DensityComparison", 2) {
    override fun validateGoal(goal: Goal) {
        if (goal.others.size != 1 || goal.others.single() == goal.entity || goal.others.single().isBlank()) {
            throw Failure("TYPE_MISMATCH", "DensityComparison needs a distinct second entity")
        }
    }
    override fun requirements(goal: Goal) = listOf(Goal("Density", goal.entity), Goal("Density", goal.others.single()))
    override fun invoke(goal: Goal, inputs: List<Result>): Result {
        val comparison = inputs[0].numeric().compareTo(inputs[1].numeric())
        val label = when {
            comparison < 0 -> "less"
            comparison > 0 -> "greater"
            else -> "equal"
        }
        return Result(goal, label, null)
    }
}

abstract class DirectMethod(final override val id: String) : Ability
class Convert : DirectMethod("method.convert") {
    fun apply(amount: BigDecimal, source: UnitKnowledge, target: UnitKnowledge): BigDecimal =
        amount.multiply(source.centimeters, precision).divide(target.centimeters, precision)
}
class UnitArithmetic : DirectMethod("method.unit_arithmetic") {
    fun apply(amount: BigDecimal, source: UnitKnowledge, add: BigDecimal, addUnit: UnitKnowledge,
              target: UnitKnowledge): BigDecimal {
        val total = amount.multiply(source.centimeters, precision)
            .add(add.multiply(addUnit.centimeters, precision), precision)
        return total.divide(target.centimeters, precision)
    }
}
class Loan : DirectMethod("method.loan") {
    fun apply(owner: String, recipient: String, item: String): Row =
        mapOf("kind" to "loan", "owner" to owner, "recipient" to recipient, "item" to item,
            "return_required" to LoanObligation().returnRequired(), "ownership_transfers" to false)
}
class Gift : DirectMethod("method.gift") {
    fun apply(owner: String, recipient: String, item: String): Row =
        mapOf("kind" to "gift", "owner" to owner, "recipient" to recipient, "item" to item,
            "return_required" to false, "ownership_transfers" to GiftOwnership().ownershipTransfers())
}

data class Registration(val id: String, val factory: () -> Ability, val prototype: Boolean = false)
fun baseDefinitions(): List<Registration> = listOf(
    Registration("concept.mass", ::Mass), Registration("concept.volume", ::Volume),
    Registration("concept.length", ::Length), Registration("concept.width", ::Width),
    Registration("concept.height", ::Height), Registration("concept.radius", ::Radius),
    Registration("concept.density", ::DensityConcept), Registration("sense.shape.cuboid", ::CuboidIdentity),
    Registration("sense.shape.cylinder", ::CylinderIdentity),
    Registration("concept.loan_obligation", ::LoanObligation), Registration("concept.gift_ownership", ::GiftOwnership),
    Registration("strategy.r0", ::ExactProvider), Registration("strategy.r1", ::BoundedBreadth),
    Registration("strategy.r2", ::BackwardGoal), Registration("strategy.r3", ::BidirectionalGoal),
    Registration("strategy.r4", ::LocalRetry),
    Registration("unit.m", ::Meter), Registration("unit.cm", ::Centimeter), Registration("unit.mm", ::Millimeter),
    Registration("method.density", ::Density), Registration("method.cuboid_volume", ::CuboidVolume),
    Registration("method.density_comparison", ::DensityComparison), Registration("method.faulty_volume", ::FaultyVolume),
    Registration("method.alternate_volume", ::AlternateVolume),
    Registration("method.restricted_volume", ::RestrictedVolume), Registration("method.cyclic_volume", ::CyclicVolume),
    Registration("method.convert", ::Convert), Registration("method.unit_arithmetic", ::UnitArithmetic),
    Registration("method.loan", ::Loan), Registration("method.gift", ::Gift),
)
