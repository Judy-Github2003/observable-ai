// Codex, 2026-12-04. Local request-scoped evidence state for the supported SL02 commitment slice.
package oa.fusion.language

internal data class TentativePossession(
    val sentence: Int, val actor: String, val item: String, val unit: String, val support: String,
)
internal data class SessionSnapshot(
    val revision: Int,
    val possessions: List<TentativePossession>,
    val acceptedEventIds: List<String>,
) {
    val identity: String get() = digest("session",revision,possessions,acceptedEventIds)
}

internal object HypotheticalSession {
    val initial = SessionSnapshot(0,emptyList(),emptyList())

    fun owner(snapshot: SessionSnapshot,sentence: Int,item: String?,unit: String?): TentativePossession? {
        if (item == null || unit == null) return null
        val matches = snapshot.possessions.filter { it.sentence == sentence && it.item == item && it.unit == unit }
        return matches.singleOrNull()
    }

    /** These facts remain within one input and carry exact source evidence. No external statements are written. */
    fun accept(snapshot: SessionSnapshot,sentence: Int,event: LanguageEvent): SessionSnapshot {
        if (event.scope != Scope.ASSERTED || event.actor == null || event.amount == null) return snapshot
        val eventId = eventIdentity(event)
        if (eventId in snapshot.acceptedEventIds) return snapshot
        val possession = if (event.kind == StructureKind.POSSESSION && event.item != null && event.unit != null)
            TentativePossession(sentence,event.actor,event.item,event.unit,eventId) else null
        return SessionSnapshot(snapshot.revision + 1,snapshot.possessions+listOfNotNull(possession),snapshot.acceptedEventIds+eventId)
    }
}

internal fun eventIdentity(event: LanguageEvent): String = digest("event",event)
