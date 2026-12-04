// Codex, 2026-12-04. Port the frozen GSC scheduler and observe rule applications when the chart accepts them.
package oa.fusion.language

internal data class ChartNode(
    val category: String,
    val start: Int,
    val stop: Int,
    val head: Int,
    val rule: String?,
    val children: List<ChartNode>,
    val score: Double,
    val flags: Set<String> = emptySet(),
) {
    val id: String = digest("chart", category, start, stop, head, rule, children.map { it.id })
    fun ancestry(): List<String> = (children.flatMap { it.ancestry() } + listOfNotNull(rule)).distinct()
}

internal data class ChartRun(
    val complete: List<ChartNode>, val attempts: Int, val exhausted: Boolean,
    val roots: Map<String,String> = emptyMap(),
)

internal class Chart(
    private val disabled: Set<String>, private val trace: LanguageTrace, private val path: String,
    private val tokenOccurrences: Map<LanguageToken,String>, private val budget: Int = 2_048, private val width: Int = 8,
) {
    private val cache = mutableMapOf<Pair<List<LanguageToken>,String>,ChartRun>()
    private val proofReads = mutableListOf<String>()
    fun checkpoint() = proofReads.size
    fun rootsSince(checkpoint: Int): List<String> = proofReads.drop(checkpoint).distinct()
    fun proof(tokens: List<LanguageToken>,category: String): List<String> {
        val run = build(tokens,category)
        val selected = run.complete.firstOrNull() ?: return emptyList()
        proofReads.add(run.roots.getValue(selected.id))
        return selected.ancestry()
    }

    fun enabled(rule: String): Boolean = rule in FrozenRules.knownRules && "GSC-RULE:$rule" !in disabled

    fun build(tokens: List<LanguageToken>, resultCategory: String = "CLAUSE"): ChartRun =
        cache.getOrPut(tokens to resultCategory) { calculate(tokens,resultCategory) }

    private fun calculate(tokens: List<LanguageToken>, resultCategory: String): ChartRun {
        if (tokens.isEmpty()) return ChartRun(emptyList(), 0, false)
        val arguments = listOf(path)+tokens.map { tokenOccurrences.getValue(it) }
        trace.inspect("GSC-CHART","INVOKED",arguments,resultCategory)
        val table = HashMap<Pair<Int,Int>,MutableMap<String,MutableList<ChartNode>>>()
        val occurrences = mutableMapOf<String,String>()
        val sort = compareByDescending<ChartNode> { it.score }.thenBy { it.id }
        val byRhs = FrozenRules.rules.groupBy { it.rhs }
        var attempts = 0
        var exhausted = false
        var duplicate = 0
        var pruned = 0
        var disabledRules = 0

        fun offer(node: ChartNode): Boolean {
            val bucket = table.getOrPut(node.start to node.stop) { linkedMapOf() }.getOrPut(node.category) { mutableListOf() }
            if (bucket.any { it.id == node.id }) {
                duplicate++
                return false
            }
            bucket.add(node)
            bucket.sortWith(sort)
            if (bucket.size > width) {
                pruned++
                if (bucket.removeAt(bucket.lastIndex) == node) return false
            }
            return true
        }

        fun attempt(rule: GrammarRule, children: List<ChartNode>): ChartNode? {
            if (++attempts > budget) {
                exhausted = true
                return null
            }
            if (!enabled(rule.id)) {
                disabledRules++
                return null
            }
            val node = apply(rule, children, tokens) ?: return null
            if (!offer(node)) return null
            occurrences[node.id] = trace.produce("GSC-RULE:" + rule.id,
                children.map { occurrences.getValue(it.id) },node.id)
            return node
        }

        fun close(start: Int, end: Int) {
            val agenda = ArrayDeque(table[start to end]?.values?.flatten().orEmpty())
            while (agenda.isNotEmpty() && !exhausted) {
                val node = agenda.removeFirst()
                for (rule in byRhs[listOf(node.category)].orEmpty()) {
                    attempt(rule, listOf(node))?.let(agenda::addLast)
                }
            }
        }

        for ((index, token) in tokens.withIndex()) {
            if (exhausted) break
            for (leaf in leaves(token,index)) {
                if (offer(leaf)) occurrences[leaf.id] = trace.produce("GSC-LEAF",
                    listOf(path,tokenOccurrences.getValue(token)),leaf.id)
            }
            close(index, index + 1)
        }
        loop@ for (length in 2..tokens.size) {
            for (left in 0..tokens.size - length) {
                if (exhausted) break@loop
                val right = left + length
                for (mid in left + 1 until right) {
                    val a = table[left to mid]?.entries ?: continue
                    val b = table[mid to right]?.entries ?: continue
                    for ((x, first) in a) for ((y, second) in b) {
                        for (rule in byRhs[listOf(x,y)].orEmpty()) for (l in first) for (r in second) {
                            if (exhausted) break
                            attempt(rule, listOf(l,r))
                        }
                    }
                }
                close(left,right)
            }
        }
        val result = table[0 to tokens.size]?.get(resultCategory).orEmpty().sortedWith(sort).take(5)
        val metrics = "attempts=" + attempts + "|duplicate=" + duplicate + "|pruned=" + pruned + "|disabled=" + disabledRules
        if (exhausted) trace.inspect("GSC-CHART","BOUNDED_OUT",arguments,"CHART_RULE_BUDGET|" + metrics)
        else trace.inspect("GSC-CHART","COMPLETED",arguments,metrics)
        return ChartRun(result,minOf(attempts,budget),exhausted,result.associate { it.id to occurrences.getValue(it.id) })
    }

    private fun leaves(token: LanguageToken,index: Int): List<ChartNode> {
        val word = token.text
        val tags = linkedMapOf<String, Double>()
        fun add(category: String, bias: Double = 0.0) {
            tags[category] = maxOf(tags[category] ?: -10.0, bias)
        }
        val fixed = FrozenRules.strictClosed[word]
        if (fixed != null) {
            for (category in fixed) add(category,0.4)
        } else {
            if (word in SurfaceClasses.possession) add("EXV",0.45)
            if (word in SurfaceClasses.transfer) add("VERB",0.40)
            if (word in FrozenRules.COPULAS) add("COP",0.40)
            if (word in FrozenRules.END_PUNCT || word == ".") add("END",0.4)
            if (word in FrozenRules.DEMONSTRATIVES_BARE) add("DET_BARE",0.3)
            if (word in FrozenRules.DEMONSTRATIVES_CLF) add("DET",0.3)
            if (word in FrozenRules.COORD_CONJ) add("JOIN",0.3)
            if (word in FrozenRules.LOC_PREPS || word in FrozenRules.OBL_PREPS) add("PREP",0.3)
            if (word in FrozenRules.LOCALIZERS) add("LOC",0.3)
            if (word in SurfaceClasses.volition) add("VOL",0.3)
            if (word in SurfaceClasses.modal) add("MOD",0.3)
            if (word in SurfaceClasses.negation) add("NEG",0.3)
            if (word.startsWith("不") && word.drop(1) in (SurfaceClasses.volition + SurfaceClasses.modal)) add("NEGMOD",0.3)
            if (word in SurfaceClasses.time) add("TIME",0.3)
            if (word in FrozenRules.DEGREE_WORDS) add("DEG",0.3)
            if (word in FrozenRules.COMMON_CLASSIFIERS) add("CLF",0.3)
            val alternatives = (listOf(token.pos) + token.alternatives).distinct()
            for ((i,pos) in alternatives.withIndex()) when (pos) {
                "NOUN","PRON","PROPN" -> add("N",0.05 - i * 0.07)
                "VERB" -> add("VERB",0.06 - i * 0.07)
                "ADJ" -> { add("ADJ",0.05 - i * 0.07); add("ADJ_ADV",-0.08 - i * 0.07) }
                "ADV" -> { add("ADV",0.05 - i * 0.07); add("ADJ_ADV",-0.12 - i * 0.07) }
                "NUM" -> if (Numbers.parse(word) != null) add("NUM",0.2)
            }
            // Unknown text stays a tentative nominal leaf. No predicate or permission is guessed.
            if (tags.isEmpty() && token.pos == "X" && word.codePoints().allMatch(Character::isLetter)) add("N",-1.25)
        }
        val features = listOfNotNull(
            "pronoun".takeIf { token.pos == "PRON" },
            "proper".takeIf { token.pos == "PROPN" },
            "negation".takeIf { word in SurfaceClasses.negation },
            "location".takeIf { word in FrozenRules.LOCATION_PRONS },
        ).toSet()
        return tags.map { (category,score) -> ChartNode(category,index,index + 1,index,null,emptyList(),score,features) }
    }

    private fun apply(rule: GrammarRule, children: List<ChartNode>, tokens: List<LanguageToken>): ChartNode? {
        if (children.size == 2 && children[0].stop != children[1].start) return null
        val head = children[rule.head]
        val inherited = head.flags
        val action = when (rule.id) {
            "gsc-np-det" -> "det"
            "gsc-np-qty" -> "quantity"
            "gsc-np-owner" -> "owner"
            "gsc-np-loc" -> "location"
            "gsc-np-noun-attr" -> "bare-noun-modifier"
            "gsc-np-coord" -> "coordination"
            "gsc-ap-deg-adj","gsc-v-deg" -> "degree"
            "gsc-v-aspect" -> "aspect"
            "gsc-v-neg","gsc-cop-neg","gsc-exv-neg","gsc-vp-voice-neg" -> "negation"
            "gsc-v-vol","gsc-exv-vol","gsc-vp-voice-vol" -> "volition"
            "gsc-v-mod","gsc-cop-mod","gsc-exv-mod","gsc-vp-voice-mod" -> "modal"
            "gsc-v-negmod" -> "negation"
            else -> null
        }
        if (action != null && action in inherited) return null
        if (rule.id in setOf("gsc-np-det","gsc-np-qty","gsc-np-adj-de","gsc-np-adj-bare")
            && inherited.any { it in setOf("pronoun","proper","owner") }) return null
        if (rule.id == "gsc-np-noun-attr" && (children.first().flags.any { it in setOf("pronoun","proper","location") } ||
                inherited.any { it in setOf("pronoun","proper","owner","quantity","det") })) return null
        if (rule.id == "gsc-v-aspect" && tokens[head.head].pos == "ADJ") return null
        return ChartNode(rule.lhs,children.first().start,children.last().stop,head.head,rule.id,children,
            children.sumOf { it.score } + rule.weight, if (action == null) inherited else inherited + action)
    }
}
