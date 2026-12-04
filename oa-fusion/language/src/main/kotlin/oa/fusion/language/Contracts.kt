// Codex, 2026-12-04. Define the public, typed language and independent injection interface.
package oa.fusion.language

import java.math.BigInteger
import java.security.MessageDigest
import java.nio.ByteBuffer
import java.util.HexFormat

enum class LanguageMode { STRICT, CONTEXTUAL }
enum class LanguageStatus { ACCEPT, UNRESOLVED, REJECT }
enum class StructureKind { POSSESSION, TRANSFER, QUANTITY_QUERY, SURFACE }
enum class Scope { ASSERTED, NEGATED, MODAL, CONDITIONAL, REPORTED, INTERROGATIVE, UNKNOWN }

data class TextSpan(val startCodePoint: Int, val endCodePoint: Int, val startUtf16: Int, val endUtf16: Int)

data class LexicalEntry(
    val form: String,
    val pos: String?,
    val source: String,
    val revision: String,
    val sense: String? = null,
    val frequency: Long = 0,
)

fun interface LexicalPort {
    fun lookup(form: String): List<LexicalEntry>

    companion object {
        val EMPTY = LexicalPort { emptyList() }
    }
}

data class ClassUse(val form: String, val stableSense: String, val source: String, val revision: String)

data class LanguageToken(
    val text: String,
    val span: TextSpan,
    val pos: String,
    val evidence: List<LexicalEntry>,
    val classUses: List<ClassUse> = emptyList(),
    val alternatives: List<String> = emptyList(),
)

data class Slot(val role: String, val text: String, val span: TextSpan)

data class StructureCandidate(
    val kind: StructureKind,
    val span: TextSpan,
    val predicate: Slot,
    val slots: List<Slot>,
    val scope: Scope,
    val ruleIds: List<String> = emptyList(),
)

data class Validation(val accepted: Boolean, val reason: String)

data class LanguageEvent(
    val kind: StructureKind,
    val scope: Scope,
    val actor: String?,
    val recipient: String?,
    val item: String?,
    val unit: String?,
    val amount: BigInteger?,
    val candidate: StructureCandidate,
    val aspect: String? = null,
)

data class QuantityGoal(
    val owner: String,
    val item: String,
    val unit: String,
    val initial: BigInteger,
    val debit: BigInteger,
)

data class QuantityIdentity(val owner: String, val item: String, val unit: String)
data class QuantityHolding(val identity: QuantityIdentity, val amount: BigInteger)
data class QuantityMovement(val from: QuantityIdentity, val to: QuantityIdentity, val amount: BigInteger)
data class QuantityPlan(val initial: List<QuantityHolding>, val movements: List<QuantityMovement>, val query: QuantityIdentity)

enum class RelationKind { CLASSIFICATION, LOCATION, ATTRIBUTE }
data class Proposition(
    val kind: RelationKind,
    val subject: Slot,
    val complement: Slot,
    val scope: Scope,
    val evidence: List<String>,
)

data class LanguageStep(
    val mechanism: String,
    val inputs: List<String>,
    val output: String,
    val disposition: String,
    val contentHash: String = output,
    val reason: String = "",
)

data class LanguageResult(
    val status: LanguageStatus,
    val reason: String,
    val tokens: List<LanguageToken>,
    val candidates: List<StructureCandidate>,
    val events: List<LanguageEvent>,
    val goal: QuantityGoal?,
    val valencies: Map<StructureCandidate, PredicateCompatibility> = emptyMap(),
    val quantityPlan: QuantityPlan? = null,
    val propositions: List<Proposition> = emptyList(),
    val projectionOccurrence: String? = null,
)

// Each field is length-prefixed so trace identities cannot collide through separators in user text.
internal fun digest(kind: String, vararg values: Any?): String {
    val digest = MessageDigest.getInstance("SHA-256")
    for (value in listOf(kind, *values)) {
        if (value == null) {
            digest.update(ByteBuffer.allocate(4).putInt(-1).array())
        } else {
            val bytes = value.toString().toByteArray(Charsets.UTF_8)
            digest.update(ByteBuffer.allocate(4).putInt(bytes.size).array())
            digest.update(bytes)
        }
    }
    return kind + ":" + HexFormat.of().formatHex(digest.digest())
}

internal fun StructureCandidate.identity(): String = digest("structure", kind, span, predicate, slots, scope, ruleIds)
internal fun LanguageToken.identity(): String = digest("token", text, span, pos, evidence, classUses, alternatives)

internal class TextCoordinates(val text: String) {
    private val offsets = buildList {
        add(0)
        var index = 0
        while (index < text.length) {
            index += Character.charCount(text.codePointAt(index))
            add(index)
        }
    }
    val size: Int = offsets.lastIndex
    fun point(index: Int): Int = text.codePointAt(offsets[index])
    fun span(start: Int, end: Int): TextSpan = TextSpan(start, end, offsets[start], offsets[end])
    fun surface(start: Int, end: Int): String = text.substring(offsets[start], offsets[end])
    fun aligns(span: TextSpan): Boolean = span.startCodePoint >= 0 && span.endCodePoint <= size &&
        span.startCodePoint < span.endCodePoint && span == span(span.startCodePoint, span.endCodePoint)
    fun contains(outer: TextSpan, inner: TextSpan): Boolean = inner.startCodePoint >= outer.startCodePoint &&
        inner.endCodePoint <= outer.endCodePoint
}
