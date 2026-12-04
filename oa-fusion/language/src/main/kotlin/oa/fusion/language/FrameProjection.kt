// Codex, 2026-12-04. Adapt GSC phrase shapes and SL02 overt roles, exposing actual proofs for each proposal.
package oa.fusion.language

internal data class Clause(val tokens: List<LanguageToken>, val sentence: Int) {
    val span: TextSpan get() = TextSpan(tokens.first().span.startCodePoint, tokens.last().span.endCodePoint,
        tokens.first().span.startUtf16, tokens.last().span.endUtf16)
}

internal object FrameProjection {
    private val nominalMarkers = setOf("原来","起初","起先","最初","现在","如今","目前","后来","接着","然后","随后","原本","一开始","此时","还")
    private val overtAspect = setOf("了","已","已经","刚","刚刚","曾","曾经","把","又","先")
    private val unresolvedPronouns = setOf("他","她","它","他们","她们","它们","对方","别人","某人")
    private val classStops = setOf("而","但","或者","并且","以及","同时","然后","接着","因为","所以","那么","结果","一共","合计","其他","左右")

    fun clauses(tokens: List<LanguageToken>): List<Clause> {
        val result = mutableListOf<Clause>()
        val part = mutableListOf<LanguageToken>()
        var sentence = 0
        for (token in tokens) {
            if (token.text in SurfaceClasses.delimiters) {
                if (part.isNotEmpty()) {
                    result.add(Clause(part.toList(),sentence))
                    part.clear()
                }
                if (token.text !in FrozenRules.CLAUSE_COMMAS) sentence++
            } else part.add(token)
        }
        if (part.isNotEmpty()) result.add(Clause(part.toList(), sentence))
        return result
    }

    fun propose(
        clause: Clause, text: TextCoordinates, chart: Chart, scopesEnabled: Boolean,
    ): List<Pair<StructureCandidate,List<String>>> {
        val tokens = clause.tokens
        val candidates = linkedMapOf<StructureCandidate,List<String>>()
        fun track(proposal: () -> StructureCandidate?) {
            val from = chart.checkpoint()
            val proposed = proposal() ?: return
            candidates.putIfAbsent(proposed,chart.rootsSince(from))
        }
        for ((i, token) in tokens.withIndex()) {
            val isQueryVerb = token.text in SurfaceClasses.possession || token.text in SurfaceClasses.remaining
            if (isQueryVerb && i+1 < tokens.size && tokens[i+1].text in QUERY_WORDS) {
                track { query(clause,i,text,chart) }
            }
            if (token.text in SurfaceClasses.possession) {
                track { possession(clause,i,text,chart,scopesEnabled) }
            }
            if (token.text in SurfaceClasses.transfer) {
                track { transfer(clause,i,text,chart,scopesEnabled) }
            }
        }
        return candidates.toList()
    }

    private fun query(clause: Clause, i: Int, text: TextCoordinates, chart: Chart): StructureCandidate? {
        val all = clause.tokens
        val requirements = listOf("gsc-np-atom","gsc-qp-num-clf","gsc-np-qty","gsc-exv-base","gsc-vp-exist","gsc-clause-svo")
        if (!requirements.all(chart::enabled)) return null
        val quantity = queryQuantity(all,i+1,text) ?: return null
        val actor = actor(all.take(i),text) ?: return null
        return StructureCandidate(StructureKind.QUANTITY_QUERY,clause.span,slot("predicate",all[i]),
            listOf(actor,quantity.number,quantity.unit,quantity.item),Scope.INTERROGATIVE,
            proof(chart,all.take(i),"NP")+proof(chart,listOf(all[i]),"EXV_P"))
    }

    private fun possession(clause: Clause,i: Int,text: TextCoordinates,chart: Chart,scopesEnabled: Boolean): StructureCandidate? {
        val all = clause.tokens
        val requirements = listOf("gsc-np-atom","gsc-qp-num-clf","gsc-np-qty","gsc-exv-base","gsc-vp-exist","gsc-clause-svo")
        if (!requirements.all(chart::enabled)) return null
        val quantity = quantity(all,i+1,text) ?: return null
        val actor = actor(all.take(i),text) ?: return null
        val scope = if (scopesEnabled) inspectScope(all.take(i),all[i].text) else conservativeScope(all.take(i),all[i].text)
        return StructureCandidate(StructureKind.POSSESSION,clause.span,slot("predicate",all[i]),
            listOf(actor,quantity.number,quantity.unit,quantity.item),scope,proof(chart,all,"CLAUSE"))
    }

    private fun transfer(clause: Clause,i: Int,text: TextCoordinates,chart: Chart,scopesEnabled: Boolean): StructureCandidate? {
        val all = clause.tokens
        val requirements = mutableListOf("gsc-np-atom","gsc-qp-num-clf","gsc-np-qty","gsc-v-verb","gsc-vp-obj")
        val aspect = i+1 < all.size && all[i+1].text in SurfaceClasses.tense || all[i].text == "给了"
        if (aspect) requirements.add("gsc-v-aspect")
        val actorParts = all.take(i)
        val actor = actor(actorParts,text)
        if (actor != null) requirements.add("gsc-clause-svo")
        if (!requirements.all(chart::enabled)) return null
        // SL02 local role allocation requires overt, disjoint recipient and unit-bearing theme spans.
        val after = i+1+if (i+1 < all.size && all[i+1].text in SurfaceClasses.tense) 1 else 0
        val layout = (after+1 until all.size).firstNotNullOfOrNull { qStart ->
            val recipient = entity(all.subList(after,qStart),"recipient",text)
            val quantity = quantity(all,qStart,text)
            if (recipient == null || quantity == null) null else recipient to quantity
        } ?: return null
        val scope = if (scopesEnabled) inspectScope(actorParts,all[i].text) else conservativeScope(actorParts,all[i].text)
        // The dative extension lifts the overt recipient, then runs the frozen VP chart on the predicate and theme.
        val projected = all.subList(i,after)+all.dropWhile { it.span.startCodePoint < layout.second.number.span.startCodePoint }
        val rules = proof(chart,projected,"VP") + proof(chart, actorParts,"NP")
        return StructureCandidate(StructureKind.TRANSFER,clause.span,slot("predicate",all[i]),
            listOfNotNull(actor,layout.first,layout.second.number,layout.second.unit,layout.second.item),scope,rules.distinct())
    }

    private fun proof(chart: Chart,tokens: List<LanguageToken>,category: String): List<String> =
        chart.proof(tokens,category)

    private fun actor(tokens: List<LanguageToken>, text: TextCoordinates): Slot? {
        val candidates = tokens.dropWhile(::modifier).dropLastWhile(::modifier)
        return entity(candidates,"actor",text)
    }

    fun modifier(token: LanguageToken): Boolean = token.text in nominalMarkers ||
        token.text in SurfaceClasses.negation || token.text in SurfaceClasses.volition || token.text in SurfaceClasses.modal ||
        token.text in SurfaceClasses.condition || token.text in SurfaceClasses.reporting || token.text in SurfaceClasses.time ||
        token.text in overtAspect || (token.text.startsWith("不") && token.text.drop(1) in SurfaceClasses.volition + SurfaceClasses.modal)

    fun entity(tokens: List<LanguageToken>, role: String, text: TextCoordinates): Slot? {
        val body = covered(tokens,role,text) ?: return null
        if (body.text in unresolvedPronouns || tokens.any { token -> token.text in classStops || token.pos == "NUM"
                    || token.text in SurfaceClasses.possession || token.text in SurfaceClasses.transfer ||
                    token.text in SurfaceClasses.query || token.text in FrozenRules.QUOTE_MARKS || token.text in SurfaceClasses.negation }) return null
        if (body.text.codePointCount(0,body.text.length) > 16 || !body.text.codePoints().allMatch(Character::isLetter)) return null
        return body
    }

    private data class Quantity(val number: Slot,val unit: Slot,val item: Slot)

    private fun quantity(all: List<LanguageToken>,start: Int,text: TextCoordinates): Quantity? {
        if (start >= all.size) return null
        for (qEnd in start+1..minOf(all.size-2,start+5)) {
            val figure = covered(all.subList(start,qEnd),"quantity",text) ?: continue
            if (Numbers.parse(figure.text) == null) continue
            val unit = all[qEnd]
            if (unit.text !in FrozenRules.COMMON_CLASSIFIERS) continue
            val item = entity(all.subList(qEnd+1,all.size),"item",text) ?: continue
            return Quantity(figure,slot("unit",unit),item)
        }
        return null
    }

    private fun queryQuantity(all: List<LanguageToken>,index: Int,text: TextCoordinates): Quantity? {
        if (index+1 >= all.size) return null
        val query = all[index]
        val q = query.text
        if (q !in QUERY_WORDS) return null
        val logicalMarker = when {
            q.startsWith("多少") -> "多少"
            else -> "几"
        }
        val unitSuffix = q.removePrefix(logicalMarker)
        if (unitSuffix.isNotEmpty()) {
            if (unitSuffix !in FrozenRules.COMMON_CLASSIFIERS) return null
            val mid = query.span.startCodePoint + logicalMarker.length
            val item = entity(all.subList(index+1,all.size),"item",text) ?: return null
            return Quantity(Slot("quantity",logicalMarker,text.span(query.span.startCodePoint,mid)),
                Slot("unit",unitSuffix,text.span(mid,query.span.endCodePoint)),item)
        }
        if (index+2 >= all.size || all[index+1].text !in FrozenRules.COMMON_CLASSIFIERS) return null
        val item = entity(all.subList(index+2,all.size),"item",text) ?: return null
        return Quantity(slot("quantity",query),slot("unit",all[index+1]),item)
    }

    fun covered(tokens: List<LanguageToken>,role: String,text: TextCoordinates): Slot? {
        if (tokens.isEmpty()) return null
        val span = text.span(tokens.first().span.startCodePoint,tokens.last().span.endCodePoint)
        val known = text.surface(span.startCodePoint,span.endCodePoint)
        if (known.any(Char::isWhitespace)) return null
        return Slot(role,known,span)
    }

    fun slot(role: String, token: LanguageToken) = Slot(role,token.text,token.span)

    fun inspectScope(prefix: List<LanguageToken>,verb: String): Scope {
        val words = prefix.map { it.text }
        return when {
            words.any { it in SurfaceClasses.condition } -> Scope.CONDITIONAL
            words.any { it in SurfaceClasses.reporting || it in FrozenRules.QUOTE_MARKS } -> Scope.REPORTED
            verb in SurfaceClasses.negation || words.any { it in SurfaceClasses.negation ||
                it.startsWith("不") && it.drop(1) in SurfaceClasses.volition + SurfaceClasses.modal } -> Scope.NEGATED
            words.any { it in SurfaceClasses.modal || it in SurfaceClasses.volition || it == "明天" || it == "后天" } -> Scope.MODAL
            else -> Scope.ASSERTED
        }
    }

    private fun conservativeScope(prefix: List<LanguageToken>,verb: String): Scope =
        if (inspectScope(prefix,verb) == Scope.ASSERTED) Scope.ASSERTED else Scope.UNKNOWN

    val QUERY_WORDS = setOf("多少","几","几个","多少个","多少件")
}
