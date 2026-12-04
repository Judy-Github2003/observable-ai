// Codex, 2026-12-04. Keep reviewed SSE valency independent of the GSC candidate generator.
package oa.fusion.language

enum class PermitStatus { LICENSED_MATCH, UNLICENSED_PREDICATE, MISSING_REQUIRED_SLOT, VALENCY_MISMATCH, NOT_APPLICABLE }

data class PredicateCompatibility(
    val status: PermitStatus,
    val predicate: String,
    val overt: Set<String> = emptySet(),
    val missing: Set<String> = emptySet(),
    val reviewedFamilies: Set<String> = emptySet(),
) {
    val blocks: Boolean get() = status == PermitStatus.MISSING_REQUIRED_SLOT
}

internal object Valency {
    fun check(candidate: StructureCandidate, validation: Validation): PredicateCompatibility {
        val raw = candidate.predicate.text
        if (!validation.accepted || candidate.kind == StructureKind.QUANTITY_QUERY) {
            return PredicateCompatibility(PermitStatus.NOT_APPLICABLE,raw)
        }
        val form = raw.removeSuffix("了")
        val families = when (candidate.kind) {
            StructureKind.POSSESSION -> setOf("possessive")
            StructureKind.TRANSFER -> setOf("transfer")
            StructureKind.QUANTITY_QUERY -> emptySet()
            StructureKind.SURFACE -> candidate.ruleIds.flatMap { id ->
                when (id) {
                    "gsc-vp-obj" -> listOf("transitive","placement","transfer","report")
                    "gsc-clause-sv" -> listOf("intransitive")
                    "gsc-vp-cop" -> listOf("copula")
                    "gsc-vp-exist" -> listOf("existential","possessive")
                    else -> emptyList()
                }
            }.toSet()
        }
        if (families.isEmpty()) return PredicateCompatibility(PermitStatus.NOT_APPLICABLE,raw)
        val overt = mutableSetOf<String>()
        if (candidate.slots.any { it.role == "item" } || candidate.ruleIds.any { it in setOf("gsc-vp-obj","gsc-vp-cop","gsc-vp-exist") }) {
            overt.add("object")
        }
        if (candidate.slots.any { it.role == "recipient" }) overt.add("recipient")
        val frames = FrozenValencies.frames[form].orEmpty()
        val reviewed = frames.map { it.family }.toSet()
        if (frames.isEmpty()) return PredicateCompatibility(PermitStatus.UNLICENSED_PREDICATE,form,overt)
        if (frames.any { it.family in families && it.required == overt }) {
            return PredicateCompatibility(PermitStatus.LICENSED_MATCH,form,overt,reviewedFamilies=reviewed)
        }
        // A reviewed contract can diagnose a missing slot. Unknown predicates never prove missing roles.
        val missing = frames.filter { it.required.containsAll(overt) }.flatMap { it.required - overt }.toSet()
        return if (missing.isEmpty()) PredicateCompatibility(PermitStatus.VALENCY_MISMATCH,form,overt,reviewedFamilies=reviewed)
        else PredicateCompatibility(PermitStatus.MISSING_REQUIRED_SLOT,form,overt,missing,reviewed)
    }
}
