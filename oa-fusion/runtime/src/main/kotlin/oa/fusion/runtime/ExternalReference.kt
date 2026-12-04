// Codex, 2026-12-04. Read external D/D2 references without invoking language search.
package oa.fusion.runtime

import oa.fusion.language.Scope
import oa.fusion.language.Slot
import oa.fusion.language.StructureCandidate
import oa.fusion.language.StructureKind
import oa.fusion.language.TextSpan

internal data class ExternalReference(val text: String, val candidate: StructureCandidate)

internal fun externalReference(wire: String): ExternalReference {
    val parts = wire.split('|', limit = 7)
    require(parts.size == 6) { "REFERENCE_FORMAT" }
    val text = parts[0]
    val pointCount = text.codePointCount(0, text.length)

    fun span(raw: String): TextSpan {
        val numbers = raw.split(':', limit = 3)
        require(numbers.size == 2) { "SPAN_FORMAT" }
        val start = numbers[0].toInt()
        val end = numbers[1].toInt()
        require(start >= 0 && end > start && end <= pointCount) { "SPAN_BOUNDS" }
        return TextSpan(start, end, text.offsetByCodePoints(0, start), text.offsetByCodePoints(0, end))
    }
    fun slot(role: String, rawSpan: String): Slot {
        val span = span(rawSpan)
        return Slot(role, text.substring(span.startUtf16, span.endUtf16), span)
    }
    val roles = if (parts[5].isBlank()) emptyList() else parts[5].split(',').map { raw ->
        val cells = raw.split(':', limit = 2)
        require(cells.size == 2) { "SLOT_FORMAT" }
        slot(cells[0], cells[1])
    }
    require(roles.size <= 16) { "SLOT_BUDGET" }
    return ExternalReference(text, StructureCandidate(StructureKind.valueOf(parts[1]), span(parts[3]),
        slot("predicate", parts[4]), roles, Scope.valueOf(parts[2])))
}