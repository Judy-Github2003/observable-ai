// Codex, 2026-12-04. Fuse lexical lattices, frozen chart structures, local scoped state and shared computation requests.
// OA-FUSION-01R extends the typed chain and records the candidate and decision graph during calculation.
package oa.fusion.language

class LanguageRuntime(private val lexicon: LexicalPort = LexicalPort.EMPTY) {
    private data class Analysis(
        val path: String,
        val tokens: List<LanguageToken>,
        val candidates: List<StructureCandidate> = emptyList(),
        val events: List<LanguageEvent> = emptyList(),
        val valencies: Map<StructureCandidate,PredicateCompatibility> = emptyMap(),
        val quantity: QuantityProjection? = null,
        val propositions: List<Proposition> = emptyList(),
        val witness: String? = null,
        val reason: String,
    )

    /** Read-only analysis. Only the caller's formal kernel executes a projected quantity plan. */
    fun analyze(
        text: String, disabled: Set<String> = emptySet(), mode: LanguageMode = LanguageMode.CONTEXTUAL,
        teacherWords: List<String>? = null, observe: (LanguageStep) -> Unit = {},
    ): LanguageResult {
        val trace = LanguageTrace(observe)
        fun invalid(status: LanguageStatus, reason: String): LanguageResult {
            trace.inspect("GSC-INPUT","REJECTED",emptyList(),reason)
            return empty(status,reason)
        }
        if (text.length > 768 || text.codePointCount(0,text.length) > 384) {
            return invalid(LanguageStatus.UNRESOLVED,"LANGUAGE_INPUT_BUDGET")
        }
        if (text.isBlank()) return invalid(LanguageStatus.REJECT,"BLANK_LANGUAGE_REQUEST")
        if (text.codePoints().anyMatch { it in 0xD800..0xDFFF }) return invalid(LanguageStatus.REJECT,"INVALID_UNICODE_SCALAR")
        if ("GSC-INPUT" in disabled) return invalid(LanguageStatus.UNRESOLVED,"LANGUAGE_INPUT_DISABLED")
        val coordinates = TextCoordinates(text)
        val input = trace.produce("GSC-INPUT",emptyList(),digest("input",text))
        val segmentation = Lattice(lexicon).segment(coordinates,disabled,trace,input,teacherWords)
        val mechanism = when {
            teacherWords != null -> "TEACHER-SEG"
            "STCN-SEG" in disabled -> "GREEDY-SEG"
            else -> "STCN-SEG"
        }
        val segmentationFailure = when {
            !segmentation.aligned -> "TEACHER_BOUNDARIES_MISMATCH"
            segmentation.exhausted -> "SEGMENTATION_BUDGET"
            segmentation.paths.isEmpty() -> "NO_ALIGNED_TOKEN_PATH"
            else -> null
        }
        if (segmentationFailure != null) {
            trace.inspect(mechanism,if (segmentation.exhausted) "BOUNDED_OUT" else "REJECTED",listOf(input),segmentationFailure)
            return empty(if (segmentation.aligned) LanguageStatus.UNRESOLVED else LanguageStatus.REJECT,segmentationFailure)
        }
        val analyses = segmentation.paths.map { tokens ->
            val path = trace.produce(mechanism,listOf(input)+tokens.map { segmentation.tokens.getValue(it) },
                digest("segmentation-path",tokens.map(LanguageToken::identity)))
            analyzePath(coordinates,tokens,disabled,mode,trace,path,segmentation.tokens)
        }
        val withPlans = analyses.filter { it.quantity?.plan != null }
        val withPropositions = analyses.filter { it.propositions.isNotEmpty() }
        val distinctPlans = withPlans.map { it.quantity?.plan }.distinct()
        val distinctPropositions = withPropositions.map { it.propositions.map { p -> p.copy(evidence=emptyList()) } }.distinct()
        val conflict = when {
            distinctPlans.size > 1 -> "ALTERNATE_GOALS"
            withPlans.isEmpty() && distinctPropositions.size > 1 -> "ALTERNATE_PROPOSITIONS"
            else -> null
        }
        val selected = withPlans.firstOrNull() ?: withPropositions.firstOrNull() ?:
            analyses.firstOrNull { it.events.isNotEmpty() } ?: analyses.first()
        val reason = conflict ?: selected.reason
        val decisionInputs = analyses.map { it.witness ?: it.path }
        val selection = trace.produce("LANGUAGE-SELECT",decisionInputs,
            digest("path-selection",selected.tokens.map(LanguageToken::identity),reason),reason)
        val quantity = selected.quantity?.takeIf { conflict == null }
        val propositions = if (conflict == null) selected.propositions else emptyList()
        val projection = when {
            quantity?.plan != null -> trace.produce("L2G-BRIDGE",listOf(selection,requireNotNull(selected.witness)),
                quantity.legacy?.let(::goalIdentity) ?: digest("quantity-plan",quantity.plan),reason)
            propositions.isNotEmpty() -> trace.produce("SEMANTIC-PROPOSITION",listOf(selection,requireNotNull(selected.witness)),
                digest("propositions",propositions),reason)
            else -> {
                trace.inspect("L2G-BRIDGE","REJECTED",listOf(selection),reason)
                null
            }
        }
        return LanguageResult(if (projection == null) LanguageStatus.UNRESOLVED else LanguageStatus.ACCEPT,reason,
            selected.tokens,selected.candidates,selected.events,quantity?.legacy,selected.valencies,quantity?.plan,
            propositions,projection)
    }

    fun validate(text: String, candidate: StructureCandidate): Validation = StructureValidator.validate(text,candidate)

    fun goalIdentity(goal: QuantityGoal): String = digest("quantity-goal",goal)

    private fun analyzePath(
        text: TextCoordinates, tokens: List<LanguageToken>, disabled: Set<String>, mode: LanguageMode,
        trace: LanguageTrace, path: String, tokenOccurrences: Map<LanguageToken,String>,
    ): Analysis {
        fun boundary(reason: String): Analysis {
            trace.inspect("GSC-CHART","REJECTED",listOf(path),reason)
            return Analysis(path,tokens,reason=reason)
        }
        if ("GSC-CHART" in disabled) return boundary("STRUCTURE_DISABLED")
        val clauses = FrameProjection.clauses(tokens)
        if (clauses.size > 8 || clauses.any { it.tokens.size > 32 }) return boundary("STRUCTURE_INPUT_BUDGET")
        val scoped = "SCVC-SEM" !in disabled
        val chart = Chart(disabled,trace,path,tokenOccurrences)
        val candidates = mutableListOf<StructureCandidate>()
        val events = mutableListOf<LanguageEvent>()
        val valencies = linkedMapOf<StructureCandidate,PredicateCompatibility>()
        val eventOccurrences = mutableListOf<String>()
        val propositionOccurrences = mutableListOf<String>()
        val propositions = mutableListOf<Proposition>()
        var state = HypotheticalSession.initial
        var stateOccurrence: String? = null
        val stateSupport = mutableMapOf<String,String>()
        val quoted = tokens.any { it.text in FrozenRules.QUOTE_MARKS && it.text !in setOf("：",":") }

        for (clause in clauses) {
            val clauseInputs = listOf(path)+clause.tokens.map { tokenOccurrences.getValue(it) }
            val typed = FrameProjection.propose(clause,text,chart,scoped)
            val proposed = if (typed.isNotEmpty()) typed else {
                val chartRun = chart.build(clause.tokens)
                chartRun.complete.map { root ->
                    val predicate = FrameProjection.slot("predicate",clause.tokens[root.head])
                    val scope = when {
                        "negation" in root.flags -> Scope.NEGATED
                        "volition" in root.flags || "modal" in root.flags -> Scope.MODAL
                        else -> Scope.UNKNOWN
                    }
                    StructureCandidate(StructureKind.SURFACE,clause.span,predicate,emptyList(),scope,root.ancestry()) to
                        listOf(chartRun.roots.getValue(root.id))
                }
            }
            val admitted = linkedMapOf<StructureCandidate,String>()
            for ((candidate,proof) in proposed) {
                candidates.add(candidate)
                val structure = trace.produce("GSC-CHART",clauseInputs+proof,candidate.identity(),candidate.kind.name)
                if ("GSC-VALID" in disabled) {
                    trace.inspect("GSC-VALID","DISABLED",listOf(structure),"VALIDATION_DISABLED")
                    continue
                }
                val validation = validate(text.text,candidate)
                if (!validation.accepted) {
                    trace.inspect("GSC-VALID","REJECTED",listOf(structure),validation.reason)
                    continue
                }
                val validated = trace.produce("GSC-VALID",listOf(structure),digest("validation",candidate.identity(),validation),
                    validation.reason)
                if ("SSE-VAL" in disabled) {
                    trace.inspect("SSE-VAL","DISABLED",listOf(validated),"VALENCY_REVIEW_DISABLED")
                    admitted[candidate] = validated
                    continue
                }
                val permit = Valency.check(candidate,validation)
                valencies[candidate] = permit
                if (permit.blocks) trace.inspect("SSE-VAL","REJECTED",listOf(validated),permit.status.name)
                else admitted[candidate] = trace.produce("SSE-VAL",listOf(validated),
                    digest("valency-permit",candidate.identity(),permit),permit.status.name)
            }
            val typedAdmission = admitted.filterKeys { it.kind != StructureKind.SURFACE }
            if (typedAdmission.size > 1) {
                trace.inspect("SL2-EVENT","REJECTED",typedAdmission.values.toList(),"AMBIGUOUS_CLAUSE_EVENTS")
                continue
            }
            val applicable = typedAdmission.entries.singleOrNull()
            if (applicable != null && "SL2-EVENT" !in disabled) {
                val (candidate,admittedCandidate) = applicable
                val roles = candidate.slots.associate { it.role to it.text }
                val overtAspect = hasAspect(text,candidate)
                val territory = text.surface(0,candidate.span.startCodePoint)
                val antecedent = if (mode == LanguageMode.CONTEXTUAL && "SL2-STATE" !in disabled &&
                    roles["actor"] == null && candidate.scope == Scope.ASSERTED)
                    HypotheticalSession.owner(state,clause.sentence,roles["item"],roles["unit"]) else null
                val antecedentInput = antecedent?.let {
                    val support = listOfNotNull(stateOccurrence,stateSupport[it.support])
                    trace.produce("SL2-STATE",support,digest("session-actor-read",it), "LOCAL_UNIQUE_OVERT_ACTOR")
                }
                val scope = when {
                    candidate.kind == StructureKind.TRANSFER && overtAspect == null && candidate.scope == Scope.ASSERTED -> Scope.UNKNOWN
                    candidate.kind != StructureKind.QUANTITY_QUERY && uncertainDocumentTerritory(territory) -> Scope.UNKNOWN
                    else -> candidate.scope
                }
                val scopeInput = if (scoped) trace.produce("SCVC-SEM",listOf(admittedCandidate),
                    digest("scope",scope,candidate.span),scope.name) else admittedCandidate
                val event = LanguageEvent(candidate.kind,scope,roles["actor"] ?: antecedent?.actor,
                    roles["recipient"],roles["item"],roles["unit"],roles["quantity"]?.let(Numbers::parse),candidate,overtAspect)
                val eventOccurrence = trace.produce("SL2-EVENT",listOf(scopeInput)+listOfNotNull(antecedentInput),eventIdentity(event),
                    if (antecedent == null) "OVERT_ROLES" else "CONTEXTUAL_ACTOR")
                events.add(event)
                eventOccurrences.add(eventOccurrence)
                if ("SL2-STATE" !in disabled) {
                    val next = HypotheticalSession.accept(state,clause.sentence,event)
                    if (next != state) {
                        stateOccurrence = trace.produce("SL2-STATE",listOf(eventOccurrence)+listOfNotNull(stateOccurrence),
                            next.identity,"LOCAL_STATE_ADVANCE")
                        stateSupport[eventIdentity(event)] = eventOccurrence
                        state = next
                    }
                }
            }
            if (typed.isEmpty() && "SL2-RELATION" !in disabled && "GSC-VALID" !in disabled) {
                val relation = PropositionProjection.propose(clause,text,chart,scoped)
                for (proposal in relation) {
                    val proposition = proposal.proposition
                    val built = trace.produce("SL2-RELATION",clauseInputs+proposal.proof,
                        digest("relation-candidate",proposition,proposal.predicate))
                    val scope = when {
                        quoted || uncertainDocumentTerritory(text.surface(0,clause.span.startCodePoint)) ->
                            if (proposition.scope == Scope.ASSERTED) Scope.UNKNOWN else proposition.scope
                        else -> proposition.scope
                    }
                    val raw = proposition.copy(scope=scope)
                    val ref = if (scoped) trace.produce("SCVC-SEM",listOf(built),digest("relation-scope",scope,clause.span),
                        scope.name) else built
                    propositions.add(raw)
                    propositionOccurrences.add(trace.produce("PROPOSITION-CANDIDATE",listOf(ref),digest("proposition",raw)))
                }
            }
        }

        fun result(reason: String, quantity: QuantityProjection? = null, relations: List<Proposition> = emptyList()): Analysis {
            val inputs = listOf(path)+eventOccurrences+propositionOccurrences+quantity?.bindings.orEmpty()
            val witness = trace.produce("LANGUAGE-PATH-RESULT",inputs,
                digest("path-result",quantity?.plan,relations,reason),reason)
            return Analysis(path,tokens,candidates,events,valencies,quantity,relations,witness,reason)
        }
        if ("GSC-VALID" in disabled) return result("VALIDATION_DISABLED")
        if ("SSE-VAL" in disabled) return result("VALENCY_REVIEW_DISABLED")
        if (events.isEmpty() && clauses.isNotEmpty() && clauses.size == propositions.size) {
            return result("TYPED_PROPOSITIONS_PROJECTED",relations=propositions)
        }
        if ("SL2-EVENT" in disabled) return result("EVENT_PROJECTION_DISABLED")
        if ("L2G-BRIDGE" in disabled) return result("GOAL_PROJECTION_DISABLED")
        if (quoted) return result("QUOTED_OR_REPORTED_CONTEXT")
        val quantity = QuantityPlanning.project(events,clauses.size,eventOccurrences,trace)
        return result(quantity.reason,quantity)
    }

    private fun uncertainDocumentTerritory(prefix: String): Boolean {
        val trimmed = prefix.trimStart()
        return (SurfaceClasses.condition+SurfaceClasses.reporting.filter { it.length > 1 }).any(trimmed::startsWith)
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

    private fun empty(status: LanguageStatus,reason: String) =
        LanguageResult(status,reason,emptyList(),emptyList(),emptyList(),null)
}

