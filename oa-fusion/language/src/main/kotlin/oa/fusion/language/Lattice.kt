// Codex, 2026-12-04. Port the bounded STCN span lattice and part of SSE02 lexical/POS projection.
package oa.fusion.language

import java.text.Normalizer
import kotlin.math.ln1p

internal object SurfaceClasses {
    val possession = setOf("有", "拥有", "持有", "没有")
    val transfer = setOf("给", "给了", "送", "送给", "赠送", "赠给", "交给", "交还", "转给")
    val remaining = setOf("还剩", "剩", "剩下", "还剩下", "还剩余", "尚有", "还有", "还剩有")
    val negation = setOf("不", "没", "没有", "未", "未曾", "并未", "并不", "并非", "别", "勿", "从未", "尚未", "没有给", "未给", "没给", "不给")
    val volition = setOf("想", "要", "愿意", "打算", "希望", "想要")
    val modal = setOf("会", "能", "能够", "可以", "应该", "应当", "必须", "可能", "将", "敢", "肯", "或许", "预计", "能否", "尚未")
    val reporting = setOf("据说", "听说", "据悉", "传闻", "说", "称", "转述")
    val condition = setOf("如果", "假如", "倘若", "要是", "若", "假若", "倘使", "只要", "只有", "除非", "要不是", "若不是", "如果不是", "万一", "即使")
    val query = setOf("多少", "几个", "几", "多少个", "剩多少", "多少件", "是不是", "是否")
    val time = FrozenRules.TIME_WORDS + setOf("原来", "起初", "最初", "一开始", "后来", "接着", "然后", "随后", "原本")
    val delimiters = FrozenRules.CLAUSE_COMMAS + FrozenRules.END_PUNCT + setOf(".")
    val tense = FrozenRules.ASPECT_PARTICLES
    private val words = possession + transfer + remaining + negation + volition + modal + reporting + condition + query + time +
        FrozenRules.strictClosed.keys + FrozenRules.LOC_PREPS + FrozenRules.OBL_PREPS + FrozenRules.COMMON_CLASSIFIERS +
        FrozenRules.COORD_CONJ + FrozenRules.DEMONSTRATIVES_BARE + FrozenRules.DEMONSTRATIVES_CLF +
        FrozenRules.LOCALIZERS + FrozenRules.DEGREE_WORDS + FrozenRules.PURE_ADVERBIALS + FrozenRules.COPULAS
    private val longest = words.maxOf { it.length }

    fun has(surface: String) = surface in words
    fun prefixes(coordinates: TextCoordinates, start: Int): List<String> =
        (start + 1..minOf(coordinates.size, start + longest)).map { coordinates.surface(start, it) }.filter(::has)

    fun generalPos(surface: String): String = when {
        surface in delimiters || surface in FrozenRules.QUOTE_MARKS -> "PUNCT"
        surface in FrozenRules.DEMONSTRATIVES_CLF || surface in FrozenRules.DEMONSTRATIVES_BARE -> "DET"
        surface in query -> "NUM"
        surface in possession || surface in transfer || surface in remaining || surface in FrozenRules.COPULAS -> "VERB"
        surface in tense || surface == "的" || surface == "地" -> "PART"
        surface in FrozenRules.LOC_PREPS || surface in FrozenRules.OBL_PREPS -> "ADP"
        surface in FrozenRules.COMMON_CLASSIFIERS -> "NOUN"
        surface in FrozenRules.COORD_CONJ -> "CCONJ"
        surface in condition -> "SCONJ"
        surface in volition || surface in modal -> "AUX"
        surface in reporting -> "VERB"
        surface in words -> "ADV"
        else -> "X"
    }
}

internal data class Segmentation(val paths: List<List<LanguageToken>>, val attempts: Int, val exhausted: Boolean)

internal class Lattice(private val lexicon: LexicalPort) {
    private data class Arc(val token: LanguageToken, val score: Double)
    private data class Path(val tokens: List<LanguageToken>, val score: Double)
    private val ordering = compareByDescending<Path> { it.score }.thenBy { it.tokens.size }
        .thenBy { path -> path.tokens.joinToString(",") { (-it.span.endCodePoint).toString().padStart(4, '0') } }

    fun segment(
        coordinates: TextCoordinates,
        disabled: Set<String>,
        emit: (LanguageStep) -> Unit,
        budget: Int = 12_000,
    ): Segmentation {
        val size = coordinates.size
        val offset = IntArray(size + 1)
        offset[size] = size
        for (index in size - 1 downTo 0) {
            offset[index] = if (Character.isWhitespace(coordinates.point(index))) offset[index + 1] else index
        }
        if (offset[0] == size) return Segmentation(emptyList(), 0, false)
        val lexical = LexicalLookup(lexicon, "SSE-LEX" !in disabled, emit)
        val frontier = Array(size + 1) { mutableListOf<Path>() }
        frontier[offset[0]].add(Path(emptyList(), 0.0))
        val beam = if ("STCN-SEG" in disabled) 1 else 24
        var attempts = 0
        for (start in 0 until size) {
            if (frontier[start].isEmpty()) continue
            val arcs = arcs(coordinates, start, lexical, disabled)
            val options = if ("STCN-SEG" in disabled) listOf(arcs.maxBy { it.score }) else arcs
            for (path in frontier[start].sortedWith(ordering).take(beam)) {
                for (arc in options) {
                    if (++attempts > budget) return Segmentation(emptyList(), budget, true)
                    val score = path.score + arc.score + transition(path.tokens.lastOrNull()?.pos, arc.token.pos)
                    val list = frontier[offset[arc.token.span.endCodePoint]]
                    list.add(Path(path.tokens + arc.token, score))
                    if (list.size >= beam * 3) {
                        val kept = list.sortedWith(ordering).take(beam)
                        list.clear()
                        list.addAll(kept)
                    }
                }
            }
        }
        val paths = frontier[size].sortedWith(ordering).take(8).map { it.tokens }
        return Segmentation(paths, attempts, false)
    }

    private fun transition(left: String?, right: String): Double = when (left to right) {
        "NUM" to "NOUN", "DET" to "NOUN" -> 0.09
        "PROPN" to "VERB" -> 0.08
        else -> 0.0
    }

    private fun arcs(text: TextCoordinates, start: Int, lookup: LexicalLookup, disabled: Set<String>): List<Arc> {
        val ends = linkedSetOf(start + 1)
        val first = text.point(start)
        if (integerPoint(first)) {
            var end = start + 1
            while (end < text.size && end - start < 64 && integerPoint(text.point(end))) end++
            ends.add(end)
        }
        if (asciiWord(first)) {
            var end = start + 1
            while (end < text.size && end - start < 64 && asciiWord(text.point(end))) end++
            ends.add(end)
        }
        // Include archived punctuation behavior plus mathematical decimal hypotheses.
        if (Character.isDigit(first)) {
            var split = start + 1
            while (split < text.size && split - start < 64 && Character.isDigit(text.point(split))) split++
            if (split + 1 < text.size && text.point(split) in listOf('.'.code, '．'.code)) {
                var end = split + 1
                while (end < text.size && end - start < 64 && Character.isDigit(text.point(end))) end++
                if (end > split + 1) ends.add(end)
            }
        }
        for (end in start + 1..minOf(text.size, start + 8)) {
            if (Character.isWhitespace(text.point(end - 1)) || punctuation(text.point(end - 1))) break
            ends.add(end)
        }
        val closed = SurfaceClasses.prefixes(text, start).toSet()
        val arcs = mutableListOf<Arc>()
        for (end in ends) {
            val surface = text.surface(start, end)
            val numeric = Numbers.parse(surface) != null
            val mark = surface in closed
            val symbol = end == start + 1 && punctuation(first)
            val raw = if (symbol || numeric) emptyList() else lookup.entries(surface)
            val evidence = if (raw.isEmpty() && end > start + 1 && !mark && !numeric && "SSE-MORPH" !in disabled) compound(surface, lookup) else raw
            val decimal = surface.matches(DECIMAL)
            if (end > start + 1 && evidence.isEmpty() && !mark && !numeric && !decimal && !surface.codePoints().allMatch(::asciiWord)) continue

            val builtin = when {
                numeric || decimal -> "NUM"
                symbol -> "PUNCT"
                else -> SurfaceClasses.generalPos(surface)
            }
            val pos = independentPos(evidence, builtin, "SSE-POS" in disabled)
            // Verified source rows and grammar function words get different weights. The token retains its raw span.
            val grounded = evidence.isNotEmpty()
            val score = -0.53 + when {
                mark && (pos.first != "NOUN" || grounded) -> 0.40 + 0.18 * (end - start)
                mark -> 0.20 + 0.08 * (end - start)
                numeric || decimal || symbol -> 0.13 + 0.08 * (end - start)
                grounded -> 0.13 + 0.08 * (end - start) + 0.015 * ln1p(evidence.maxOf { it.frequency }.coerceAtLeast(0).toDouble())
                else -> -3.6 - 0.2 * (end - start - 1)
            }
            val classUses = if ("ES-CLASS" in disabled) emptyList() else evidence.mapNotNull {
                it.sense?.let { sense -> ClassUse(surface, sense, it.source, it.revision) }
            }.distinct()
            arcs.add(Arc(LanguageToken(surface, text.span(start, end), pos.first, evidence, classUses, pos.second), score))
        }
        return arcs
    }

    private fun compound(surface: String, lookup: LexicalLookup): List<LexicalEntry> {
        val codepoints = TextCoordinates(surface)
        if (codepoints.size !in 2..8 || codepoints.point(0) in "不未无非没".codePoints().toArray() ||
            !surface.codePoints().allMatch { Character.UnicodeScript.of(it) == Character.UnicodeScript.HAN }) return emptyList()
        val matches = mutableListOf<LexicalEntry>()
        for (mid in codepoints.size - 1 downTo 1) {
            val left = lookup.entries(codepoints.surface(0, mid)).filter { it.pos in setOf("NOUN","VERB","ADJ","PROPN") }
            val rightSurface = codepoints.surface(mid, codepoints.size)
            val right = lookup.entries(rightSurface).filter { it.pos == "NOUN" && it.form == rightSurface }
            val agent = rightSurface in setOf("员","工","者","师","手") && left.any { it.pos in setOf("VERB","NOUN") }
            if (left.isEmpty() || right.isEmpty()) continue
            if (!agent && codepoints.size == 2 && (left.filter { it.pos in setOf("NOUN","ADJ") }.map { it.source }.distinct().size < 2 ||
                right.map { it.source }.distinct().size < 2)) continue
            val parent = digest("nominal", left.first().sense, right.first().sense, mid)
            matches.add(LexicalEntry(surface, "NOUN", "SSE02-COMPOSITION", "sse02.nominal-formation.v1", parent))
        }
        return matches.take(3)
    }

    private fun independentPos(evidence: List<LexicalEntry>, builtin: String, disabled: Boolean): Pair<String, List<String>> {
        if (disabled) return builtin to listOf(builtin)
        if (builtin in setOf("PUNCT","NUM","DET","PART","SCONJ")) return builtin to listOf(builtin)
        val candidates = evidence.filter { it.pos in UPOS && it.pos != "X" }.groupBy { it.pos!! }
        if (candidates.isEmpty()) return builtin to listOf(builtin)
        val ranked = candidates.keys.sortedWith(compareByDescending<String> { tag ->
            candidates.getValue(tag).maxOf { row -> (STRENGTH[row.source] ?: 0.15) + 0.015 * ln1p(row.frequency.coerceAtLeast(0).toDouble()) }
        }.thenBy { it })
        return (if (builtin != "X") builtin else ranked.first()) to (ranked + builtin).distinct()
    }

    private class LexicalLookup(val port: LexicalPort, val enabled: Boolean, val observe: (LanguageStep) -> Unit) {
        private val cache = mutableMapOf<String,List<LexicalEntry>>()
        fun entries(surface: String): List<LexicalEntry> {
            if (!enabled) return emptyList()
            val key = Normalizer.normalize(surface, Normalizer.Form.NFKC).trim()
            return cache.getOrPut(key) {
                val rows = port.lookup(key).take(40)
                val identity = digest("lexical", key, rows)
                observe(LanguageStep("SSE-LEX", emptyList(), identity, if (rows.isEmpty()) "NO_RESULT" else "PRODUCED"))
                rows
            }
        }
    }

    companion object {
        private val UPOS = setOf("ADJ","ADP","ADV","AUX","CCONJ","DET","INTJ","NOUN","NUM","PART","PRON","PROPN","PUNCT","SCONJ","SYM","VERB","X")
        private val DECIMAL = Regex("[0-9０-９]+[.．][0-9０-９]+")
        private val STRENGTH = mapOf("UNICODE" to 3.0,"STCN01-CHARACTER" to 2.0,"SSE01-REVIEWED" to 0.9,
            "SSE01-REVIEWED-SYNTAX" to 0.8,"STCN01-REVIEWED" to 0.75,"E3-FROZEN" to 0.55,"UD-GSDSIMP" to 0.4)
        private fun punctuation(cp: Int) = Character.getType(cp) in 20..24 ||
            Character.getType(cp) in 29..30
        private fun asciiWord(cp: Int) = cp in 'A'.code..'Z'.code || cp in 'a'.code..'z'.code ||
            cp in '0'.code..'9'.code || cp in listOf('_'.code,'@'.code,'+'.code,'-'.code)
        private fun integerPoint(cp: Int) = Character.isDigit(cp) || cp in "零〇一二两三四五六七八九十百千万亿".codePoints().toArray()
    }
}

