// Codex, 2026-12-04. Adapt narrow SL02 classification, locative state and GSC adjective proofs to read-only propositions.
package oa.fusion.language

internal object PropositionProjection {
    private val classMarkers = SurfaceClasses.classMarkers
    private val stateAnchors = SurfaceClasses.locationStates
    private val locationHeads = setOf("仓库","库房","教室","会议室","工厂","小区","城市","操场","图书馆","市场",
        "村庄","广场","实验室","柜子","房","盒子","箱子","地区","学校","机构","部门","大楼","车间","室",
        "里面","里头","当中","之中","以内","附近","里","内","中","下","间","上","旁","外")
    private val whLocations = setOf("哪里","哪儿","何处","哪间房","哪个房间","什么地方","哪个地方")
    private val whWords = setOf("吗","么","呢")
    private val trailingScopeCues = (SurfaceClasses.negation + SurfaceClasses.volition + SurfaceClasses.modal +
        SurfaceClasses.time + SurfaceClasses.condition + SurfaceClasses.reporting + setOf("是否","是不是"))
        .sortedWith(compareByDescending<String> { it.length }.thenBy { it })
    private val unsafeComplement = setOf("的","地","得","也","和","或","且","但","否则")
    private val anchors = SurfaceClasses.relation + classMarkers

    data class Proposal(val proposition: Proposition, val predicate: Slot, val proof: List<String>)

    fun propose(clause: Clause, text: TextCoordinates, chart: Chart, scopesEnabled: Boolean): List<Proposal> {
        if (clause.tokens.size < 2) return emptyList()
        val tokens = clause.tokens
        val tail = tokens.last().text
        val next = clause.span.endCodePoint
        val question = tail in whWords || next < text.size && text.point(next) in setOf('？'.code,'?'.code)
        val body = if (tail in whWords) tokens.dropLast(1) else tokens
        if (body.size < 2) return emptyList()
        val candidates = mutableListOf<Proposal>()
        for (index in 1 until body.size) {
            val verb = body[index]
            val prefix = body.take(index)
            val suffix = body.drop(index+1)
            val subject = FrameProjection.entity(prefix.dropWhile(::modifier).dropLastWhile(::modifier),"subject",text)
                ?: continue
            val overtPrefix = text.surface(clause.span.startCodePoint,verb.span.startCodePoint).trimEnd()
            // A token split inside a longer source cue cannot consume part of that cue into the subject.
            val (nominalEnd,tailCues) = peelScopeTail(overtPrefix)
            val end = clause.span.startCodePoint + nominalEnd.codePointCount(0,nominalEnd.length)
            if (subject.span.endCodePoint != end) continue
            val inspected = FrameProjection.inspectScope(prefix,verb.text)
            val leadingScopeCue = trailingScopeCues.firstOrNull { cue ->
                (cue in SurfaceClasses.condition || cue in SurfaceClasses.reporting || cue in SurfaceClasses.modal ||
                    cue in SurfaceClasses.volition || cue in setOf("是否","是不是")) &&
                    cue.length < nominalEnd.length && nominalEnd.startsWith(cue)
            }
            if (leadingScopeCue != null && subject.span.startCodePoint <
                clause.span.startCodePoint + leadingScopeCue.codePointCount(0,leadingScopeCue.length)) continue
            val rawScope = when {
                question || leadingScopeCue in setOf("是否","是不是") ||
                    tailCues.any { it in setOf("是否","是不是") } -> Scope.INTERROGATIVE
                leadingScopeCue in SurfaceClasses.condition || inspected == Scope.CONDITIONAL -> Scope.CONDITIONAL
                leadingScopeCue in SurfaceClasses.reporting || inspected == Scope.REPORTED -> Scope.REPORTED
                verb.text in setOf("不是","不在") || tailCues.any { it in SurfaceClasses.negation } -> Scope.NEGATED
                leadingScopeCue in SurfaceClasses.modal || leadingScopeCue in SurfaceClasses.volition ||
                    tailCues.any { it in SurfaceClasses.volition || it in SurfaceClasses.modal } -> Scope.MODAL
                else -> inspected
            }
            val scope = if (!scopesEnabled && rawScope != Scope.ASSERTED) Scope.UNKNOWN else rawScope
            val start = chart.checkpoint()
            val kind: RelationKind
            val argument: Slot
            val evidence: List<String>
            if (verb.text in stateAnchors || verb.text == "不在") {
                val location = FrameProjection.entity(suffix,"location",text) ?: continue
                if (location.text in whLocations) {
                    if (scope != Scope.INTERROGATIVE) continue
                } else if (!locationHeads.any(location.text::endsWith) &&
                    (verb.text in setOf("在","不在","存于","存放在","保存在") ||
                        suffix.none { it.pos in setOf("NOUN","PROPN") })) continue
                if (suffix.any { it.text in unsafeComplement || it.text in anchors }) continue
                kind = RelationKind.LOCATION
                argument = location
                evidence = listOf("SL02:locative-state") + chart.proof(suffix,"NP")
            } else if (verb.text in setOf("是","不是","是一种","是一类")) {
                val complement = if (verb.text in setOf("是一种","是一类")) suffix else dropClassMarker(suffix,text) ?: continue
                argument = FrameProjection.entity(complement,"class",text) ?: continue
                if (complement.any { it.text in unsafeComplement || it.text in anchors }) continue
                kind = RelationKind.CLASSIFICATION
                evidence = listOf("SL02:is-a") + chart.proof(complement,"NP")
            } else {
                val attribute = body.drop(index)
                if (attribute.none { it.pos == "ADJ" && it.evidence.isNotEmpty() }) continue
                if (prefix.any { it.text in anchors } || attribute.any { it.text in anchors } ||
                    FrozenRules.DEGREE_WORDS.any(nominalEnd::endsWith)) continue
                evidence = chart.proof(attribute,"ADJ")
                if (chart.rootsSince(start).isEmpty()) continue
                argument = FrameProjection.covered(attribute,"attribute",text) ?: continue
                kind = RelationKind.ATTRIBUTE
            }
            candidates.add(Proposal(Proposition(kind,subject,argument,scope,evidence),
                FrameProjection.slot("predicate",verb),chart.rootsSince(start)))
        }
        return candidates.distinctBy { it.proposition.copy(evidence=emptyList()) }
    }

    private fun peelScopeTail(prefix: String): Pair<String,List<String>> {
        var nominal = prefix
        val cues = mutableListOf<String>()
        while (nominal.isNotEmpty()) {
            val cue = trailingScopeCues.firstOrNull { it.length < nominal.length && nominal.endsWith(it) } ?: break
            nominal = nominal.dropLast(cue.length).trimEnd()
            cues.add(cue)
        }
        return nominal to cues
    }

    /** Classification requires an overt source cue even if the lattice splits the marker. */
    private fun dropClassMarker(tokens: List<LanguageToken>, text: TextCoordinates): List<LanguageToken>? {
        val limit = minOf(tokens.size-1,4)
        for (stop in limit downTo 1) {
            val cue = FrameProjection.covered(tokens.take(stop),"marker",text)?.text
            if (cue in classMarkers) return tokens.drop(stop)
        }
        return null
    }

    private fun modifier(token: LanguageToken): Boolean =
        FrameProjection.modifier(token) || token.text in setOf("是否","是不是")
}

