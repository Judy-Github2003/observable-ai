// Codex, 2026-12-04. Adapt the GSC-01 structural admission boundary for direct typed reference injection.
package oa.fusion.language

internal object StructureValidator {
    private val queryMarkers = setOf("多少","几")
    private val roleSet = setOf("actor","recipient","item","unit","quantity")
    private val uncertaintyCues = SurfaceClasses.condition + SurfaceClasses.reporting + FrozenRules.QUOTE_MARKS

    fun validate(text: String, candidate: StructureCandidate): Validation {
        if (text.length > 768 || !TextCoordinates(text).aligns(candidate.span)) return failure("INVALID_CLAUSE_SPAN")
        val coordinates = TextCoordinates(text)
        if (candidate.slots.size > roleSet.size || candidate.predicate.role != "predicate") return failure("INVALID_ROLE_CARDINALITY")
        val parts = candidate.slots + candidate.predicate
        if (parts.any { !coordinates.aligns(it.span) || !coordinates.contains(candidate.span,it.span) ||
                coordinates.surface(it.span.startCodePoint,it.span.endCodePoint) != it.text }) return failure("INVALID_SLOT_SPAN")
        if (parts.sortedBy { it.span.startCodePoint }.zipWithNext().any { (a,b) -> a.span.endCodePoint > b.span.startCodePoint }) {
            return failure("OVERLAPPING_ROLES")
        }
        if (candidate.slots.any { it.role !in roleSet } || candidate.slots.map { it.role }.toSet().size != candidate.slots.size) {
            return failure("UNKNOWN_OR_DUPLICATE_ROLE")
        }
        if (candidate.ruleIds.any { it !in FrozenRules.knownRules } || candidate.ruleIds.size > FrozenRules.rules.size) {
            return failure("UNREGISTERED_RULE")
        }
        if (candidate.kind == StructureKind.SURFACE) return Validation(true,"ADMISSIBLE_SURFACE")
        val byRole = candidate.slots.associateBy { it.role }
        val required = setOf("unit","quantity","item")
        if (!byRole.keys.containsAll(required)) return failure("MISSING_QUANTITY_ROLE")
        val predicate = candidate.predicate
        val quantity = byRole.getValue("quantity")
        val unit = byRole.getValue("unit")
        val item = byRole.getValue("item")
        val actor = byRole["actor"]
        val recipient = byRole["recipient"]
        if (unit.text !in FrozenRules.COMMON_CLASSIFIERS || quantity.span.endCodePoint != unit.span.startCodePoint ||
            unit.span.endCodePoint > item.span.startCodePoint || predicate.span.endCodePoint > quantity.span.startCodePoint) return failure("INVALID_QUANTITY_LAYOUT")
        if (actor != null && actor.span.endCodePoint > predicate.span.startCodePoint) return failure("ACTOR_SCOPE_ORDER")
        val definite = when (candidate.kind) {
            StructureKind.POSSESSION -> actor != null && recipient == null && predicate.text in SurfaceClasses.possession &&
                Numbers.parse(quantity.text) != null && candidate.scope != Scope.INTERROGATIVE
            StructureKind.TRANSFER -> recipient != null && predicate.text in SurfaceClasses.transfer &&
                recipient.span.startCodePoint >= predicate.span.endCodePoint && recipient.span.endCodePoint <= quantity.span.startCodePoint &&
                Numbers.parse(quantity.text) != null && candidate.scope != Scope.INTERROGATIVE
            StructureKind.QUANTITY_QUERY -> actor != null && recipient == null &&
                predicate.text in SurfaceClasses.possession + SurfaceClasses.remaining &&
                quantity.text in queryMarkers && candidate.scope == Scope.INTERROGATIVE
            StructureKind.SURFACE -> true
        }
        if (!definite) return failure("ROLE_CONTRACT")
        if (candidate.kind != StructureKind.QUANTITY_QUERY) {
            val prefix = coordinates.surface(candidate.span.startCodePoint,predicate.span.startCodePoint)
            val rawScope = referenceScope(prefix,actor?.text,predicate.text)
            if (candidate.scope != Scope.UNKNOWN && rawScope != candidate.scope) return failure("SCOPE_CONFLICT")
        }
        return Validation(true,"ADMISSIBLE_STRUCTURE")
    }

    /** Re-read the reference marker spans independently of the candidate construction chart and selected POS. */
    private fun referenceScope(prefix: String, actor: String?, verb: String): Scope {
        val modifiers = actor?.let { prefix.replaceFirst(it,"") } ?: prefix
        val leading = modifiers.trim()
        return when {
            SurfaceClasses.condition.any(leading::startsWith) -> Scope.CONDITIONAL
            (uncertaintyCues - SurfaceClasses.condition).any(leading::contains) -> Scope.REPORTED
            verb in SurfaceClasses.negation || leading.startsWith("不") || SurfaceClasses.negation.any(leading::endsWith) -> Scope.NEGATED
            (SurfaceClasses.modal + SurfaceClasses.volition + setOf("明天","后天")).any(leading::contains) -> Scope.MODAL
            else -> Scope.ASSERTED
        }
    }

    private fun failure(reason: String) = Validation(false,reason)
}
