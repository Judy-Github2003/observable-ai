// Codex, 2026-12-04. Fuse lexical lattices, frozen chart structures, scoped events and shared computation requests.
package oa.fusion.language

import java.text.Normalizer

class LanguageRuntime(private val lexicon: LexicalPort = LexicalPort.EMPTY) {
    private data class StateRead(val before: SessionSnapshot,val after: SessionSnapshot,val source: String?)

    private data class Analysis(
        val tokens: List<LanguageToken>,
        val candidates: List<StructureCandidate>,
        val events: List<LanguageEvent>,
        val goal: QuantityGoal?,
        val reason: String,
        val valencies: Map<StructureCandidate, PredicateCompatibility> = emptyMap(),
        val states: Map<LanguageEvent, StateRead> = emptyMap(),
    )

    /** The assessment is read-only. The caller must supply a separate kernel to execute the resulting exact goal. */
    fun analyze(text: String, disabled: Set<String> = emptySet(), observe: (LanguageStep) -> Unit = {}): LanguageResult {
        if (text.length > 768 || text.codePointCount(0,text.length) > 384) {
            return empty(LanguageStatus.UNRESOLVED,"LANGUAGE_INPUT_BUDGET")
        }
        if (text.isBlank()) return empty(LanguageStatus.REJECT,"BLANK_LANGUAGE_REQUEST")
        if (!validScalars(text)) return empty(LanguageStatus.REJECT,"INVALID_UNICODE_SCALAR")
        if ("GSC-INPUT" in disabled) return empty(LanguageStatus.UNRESOLVED,"LANGUAGE_INPUT_DISABLED")
        val coordinates = TextCoordinates(text)
        val inputId = digest("input",text)
        observe(LanguageStep("GSC-INPUT", emptyList(), inputId,"PRODUCED"))
        val paths = Lattice(lexicon).segment(coordinates,disabled,observe)
        val pathMechanism = if ("STCN-SEG" in disabled) "GREEDY-SEG" else "STCN-SEG"
        val pathId = digest("segmentation",paths.paths.map { path -> path.map { it.identity() } }, paths.attempts)
        observe(LanguageStep(pathMechanism,listOf(inputId),pathId,if (paths.exhausted) "REJECTED" else "PRODUCED"))
        if (paths.exhausted) return empty(LanguageStatus.UNRESOLVED,"SEGMENTATION_BUDGET")
        if (paths.paths.isEmpty()) return empty(LanguageStatus.UNRESOLVED,"NO_ALIGNED_TOKEN_PATH")
        val analyses = paths.paths.map { analyzePath(coordinates,it,disabled) }
        val withGoals = analyses.filter { it.goal != null }
        val conflicting = withGoals.map { it.goal }.distinct().size > 1
        val selected = when {
            conflicting -> withGoals.first().copy(goal=null,reason="ALTERNATE_GOALS")
            withGoals.isNotEmpty() -> withGoals.first()
            else -> analyses.firstOrNull { it.events.isNotEmpty() } ?: analyses.first()
        }
        val ids = selected.tokens.map { token ->
            val lexicalRefs = if (token.evidence.isEmpty()) emptyList() else listOf(digest("lexical",
                Normalizer.normalize(token.text,Normalizer.Form.NFKC).trim(),token.evidence))
            val mechanism = if ("SSE-POS" in disabled) "SHAPE-POS" else "SSE-POS"
            val tokenId = token.identity()
            if (token.evidence.firstOrNull()?.source == "SSE02-COMPOSITION") {
                observe(LanguageStep("SSE-MORPH",listOf(pathId),lexicalRefs.single(),"PRODUCED"))
            }
            observe(LanguageStep(mechanism,listOf(pathId)+lexicalRefs,tokenId,"CONSUMED"))
            for (use in token.classUses) {
                observe(LanguageStep("ES-CLASS", listOf(tokenId),digest("class-use",use),"PRODUCED"))
            }
            tokenId
        }
        selected.candidates.forEach { candidate ->
            val candidateId = candidate.identity()
            val backingTokens = selected.tokens.zip(ids).filter { (token,_) ->
                coordinates.contains(candidate.span,token.span)
            }.map { it.second }
            val ruleRefs = candidate.ruleIds.map { rule ->
                val ruleId = digest("grammar-rule-use",candidateId,rule)
                observe(LanguageStep("GSC-RULE:$rule",backingTokens,ruleId,"PRODUCED"))
                ruleId
            }
            observe(LanguageStep("GSC-CHART",backingTokens+ruleRefs,candidateId,"PRODUCED"))
            if ("GSC-VALID" !in disabled) {
                val validation = validate(text,candidate)
                val validationId = digest("validation",candidateId,validation)
                observe(LanguageStep("GSC-VALID",listOf(candidateId),validationId,
                    if (validation.accepted) "CONSUMED" else "REJECTED"))
                selected.valencies[candidate]?.let { permit ->
                    observe(LanguageStep("SSE-VAL",listOf(validationId),permitIdentity(candidate,permit),
                        if (permit.blocks) "REJECTED" else "CONSUMED"))
                }
            }
        }
        val eventRefs = selected.events.map { event ->
            val id = eventIdentity(event)
            val candidateId = event.candidate.identity()
            val validation = validate(text,event.candidate)
            val input = digest("validation",candidateId,validation)
            val scopeId = if ("SCVC-SEM" !in disabled) {
                val scoped = digest("scope",event.scope,event.candidate.span)
                observe(LanguageStep("SCVC-SEM",listOf(input),scoped,"CONSUMED"))
                scoped
            } else input
            val stateRead = selected.states[event]
            val inputs = listOf(input,scopeId) + listOfNotNull(
                selected.valencies[event.candidate]?.let { permitIdentity(event.candidate,it) },
                stateRead?.source?.let { stateRead.before.identity },
            )
            observe(LanguageStep("SL2-EVENT",inputs.distinct(),id,"CONSUMED"))
            if (stateRead != null && stateRead.before != stateRead.after) {
                observe(LanguageStep("SL2-STATE",listOf(id)+listOfNotNull(stateRead.source),stateRead.after.identity,"CONSUMED"))
            }
            id
        }
        if (selected.goal != null) {
            val goalId = goalIdentity(selected.goal)
            observe(LanguageStep("L2G-BRIDGE",eventRefs,goalId,"CONSUMED"))
        } else if (selected.events.isNotEmpty()) {
            observe(LanguageStep("L2G-BRIDGE",eventRefs,digest("unresolved",selected.reason,eventRefs),"REJECTED"))
        }
        val status = if (selected.goal != null) LanguageStatus.ACCEPT else LanguageStatus.UNRESOLVED
        return LanguageResult(status,selected.reason,selected.tokens,selected.candidates,selected.events,selected.goal,selected.valencies)
    }

    fun validate(text: String, candidate: StructureCandidate): Validation = StructureValidator.validate(text,candidate)

    fun goalIdentity(goal: QuantityGoal): String = digest("quantity-goal",goal)

    private fun permitIdentity(candidate: StructureCandidate,permit: PredicateCompatibility): String =
        digest("valency-permit",candidate.identity(),permit)

    private fun analyzePath(text: TextCoordinates, tokens: List<LanguageToken>, disabled: Set<String>): Analysis {
        if ("GSC-CHART" in disabled) return Analysis(tokens,emptyList(),emptyList(),null,"STRUCTURE_DISABLED")
        val chart = Chart(disabled)
        val clauses = FrameProjection.clauses(tokens)
        if (clauses.size > 8 || clauses.any { it.tokens.size > 32 }) {
            return Analysis(tokens,emptyList(),emptyList(),null,"STRUCTURE_INPUT_BUDGET")
        }
        val scoped = "SCVC-SEM" !in disabled
        val pairs = clauses.flatMap { clause ->
            val typed = FrameProjection.propose(clause,text,chart,scoped)
            val surfaces = if (typed.isEmpty()) {
                chart.build(clause.tokens).complete.map { root ->
                    val predicate = FrameProjection.slot("predicate",clause.tokens[root.head])
                    val scope = when {
                        "negation" in root.flags -> Scope.NEGATED
                        "volition" in root.flags || "modal" in root.flags -> Scope.MODAL
                        else -> Scope.UNKNOWN
                    }
                    StructureCandidate(StructureKind.SURFACE,clause.span,predicate,emptyList(),scope,root.ancestry())
                }
            } else emptyList()
            (typed+surfaces).map { clause.sentence to it }
        }
        val candidates = pairs.map { it.second }
        if ("GSC-VALID" in disabled) return Analysis(tokens,candidates,emptyList(),null,"VALIDATION_DISABLED")
        val validations = candidates.associateWith { validate(text.text,it) }
        val permits = if ("SSE-VAL" in disabled) emptyMap() else validations.mapValues { (candidate,validation) ->
            Valency.check(candidate,validation)
        }
        fun result(events: List<LanguageEvent>,goal: QuantityGoal?,reason: String,states: Map<LanguageEvent, StateRead> = emptyMap()) =
            Analysis(tokens,candidates,events,goal,reason,permits,states)
        if ("SL2-EVENT" in disabled) return result(emptyList(),null,"EVENT_PROJECTION_DISABLED")
        val events = mutableListOf<LanguageEvent>()
        val stateReads = linkedMapOf<LanguageEvent, StateRead>()
        var state = HypotheticalSession.initial
        val typed = pairs.filter { (_,candidate) -> candidate.kind != StructureKind.SURFACE &&
            validations.getValue(candidate).accepted && permits[candidate]?.blocks != true }
        val disambiguated = typed.groupBy { it.second.span }
        for ((sentence,candidate) in typed) {
            if (disambiguated.getValue(candidate.span).size > 1) continue
            val roles = candidate.slots.associate { it.role to it.text }
            val overtAspect = hasAspect(text,candidate)
            val territory = text.surface(0,candidate.span.startCodePoint)
            val antecedent = if ("SL2-STATE" !in disabled && roles["actor"] == null)
                HypotheticalSession.owner(state,sentence,roles["item"],roles["unit"]) else null
            val actor = roles["actor"] ?: antecedent?.actor
            val scope = when {
                candidate.kind == StructureKind.TRANSFER && overtAspect == null && candidate.scope == Scope.ASSERTED -> Scope.UNKNOWN
                candidate.kind != StructureKind.QUANTITY_QUERY && uncertainDocumentTerritory(territory) -> Scope.UNKNOWN
                else -> candidate.scope
            }
            val event = LanguageEvent(candidate.kind,scope,actor,roles["recipient"],roles["item"],roles["unit"],
                roles["quantity"]?.let(Numbers::parse),candidate,overtAspect)
            events.add(event)
            if ("SL2-STATE" !in disabled) {
                val next = HypotheticalSession.accept(state,sentence,event)
                stateReads[event] = StateRead(state,next,antecedent?.support)
                state = next
            }
        }
        // Disabling permit review cannot admit a calculation that would have failed the safety gate.
        if ("SSE-VAL" in disabled) return result(events,null,"VALENCY_REVIEW_DISABLED",stateReads)
        if ("L2G-BRIDGE" in disabled) return result(events,null,"GOAL_PROJECTION_DISABLED",stateReads)
        if (clauses.size != 3 || events.size != 3) {
            return result(events,null,"INCOMPLETE_OR_AMBIGUOUS_EVENT_CHAIN",stateReads)
        }
        if (tokens.any { it.text in FrozenRules.QUOTE_MARKS && it.text !in setOf("：",":") }) {
            return result(events,null,"QUOTED_OR_REPORTED_CONTEXT",stateReads)
        }
        val reason = when {
            events.map { it.kind } != listOf(StructureKind.POSSESSION,StructureKind.TRANSFER,StructureKind.QUANTITY_QUERY) ->
                "UNSUPPORTED_EVENT_ORDER"
            events.take(2).any { it.scope != Scope.ASSERTED } -> "NON_ASSERTED_EVENT"
            else -> null
        }
        if (reason != null) return result(events,null,reason,stateReads)
        val (possession,transfer,query) = events
        val owner = possession.actor ?: return result(events,null,"UNKNOWN_OWNER",stateReads)
        val item = possession.item ?: return result(events,null,"UNKNOWN_ITEM",stateReads)
        val unit = possession.unit ?: return result(events,null,"UNKNOWN_UNIT",stateReads)
        val initial = possession.amount ?: return result(events,null,"UNKNOWN_INITIAL_QUANTITY",stateReads)
        val debit = transfer.amount ?: return result(events,null,"UNKNOWN_TRANSFER_QUANTITY",stateReads)
        if (owner != query.actor || owner != transfer.actor || transfer.recipient == null || owner == transfer.recipient) {
            return result(events,null,"INCOMPATIBLE_EVENT_IDENTITIES",stateReads)
        }
        if (item != query.item || item != transfer.item || unit != query.unit || unit != transfer.unit) {
            return result(events,null,"INCOMPATIBLE_ITEM_OR_UNIT",stateReads)
        }
        if (debit > initial) return result(events,null,"INCONSISTENT_EVENT_QUANTITIES",stateReads)
        return result(events,QuantityGoal(owner,item,unit,initial,debit),"EXACT_GOAL_PROJECTED",stateReads)
    }

    private fun uncertainDocumentTerritory(prefix: String): Boolean {
        // No open discourse carry-over from a higher-order reported or conditional proposition.
        val trimmed = prefix.trimStart()
        return (SurfaceClasses.condition + SurfaceClasses.reporting.filter { it.length > 1 }).any(trimmed::startsWith)
    }

    private fun hasAspect(text: TextCoordinates, candidate: StructureCandidate): String? {
        if (candidate.predicate.text.endsWith("了")) return "了"
        val end = candidate.predicate.span.endCodePoint
        if (end >= text.size) return null
        val mark = text.surface(end,end+1)
        if (mark == "了") return mark
        val prefix = text.surface(candidate.span.startCodePoint,candidate.predicate.span.startCodePoint)
        return listOf("已经","刚刚","曾经","已","刚","曾").firstOrNull(prefix::endsWith)
    }

    private fun validScalars(text: String): Boolean = text.codePoints().noneMatch { it in 0xD800..0xDFFF }
    private fun empty(status: LanguageStatus,reason: String) =
        LanguageResult(status,reason,emptyList(),emptyList(),emptyList(),null)
}

