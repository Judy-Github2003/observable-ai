// Gemini 4 Neon, 2026-12-04. Internal goal parsing helpers (encapsulated from other Spring Modulith modules).
package oa.fusion.runtime.internal

import oa.fusion.contract.SemanticSlot
import oa.fusion.contract.TypedArgument
import oa.fusion.kernel.SlotSemantics
import oa.fusion.kernel.TypedSemanticProfile

internal data class ParsedInvokeGoal(
    val purpose: String,
    val arguments: Map<String, TypedArgument>,
    val expectedOutput: SemanticSlot,
    val scope: String,
)

internal data class ParsedSemanticCompose(
    val normalizedComposeText: String,
    val purpose: String,
    val semantics: TypedSemanticProfile?,
)

internal object GoalSyntaxParser {
    private val invokePattern = Regex(
        "invoke\\s+([A-Za-z][A-Za-z0-9_.-]{0,63})\\(([^()]*)\\)\\s*->\\s*([A-Za-z][A-Za-z0-9]{0,15})(?:\\[([^\\]]*)\\])?",
        RegexOption.IGNORE_CASE,
    )
    private val composePattern = Regex(
        "compose\\s+([A-Za-z][A-Za-z0-9_-]{0,31})\\(([^()]*)\\)\\s*->\\s*(Int64|String|Bool3)(?:\\[([^\\]]*)\\])?",
        RegexOption.IGNORE_CASE,
    )
    private val argPattern = Regex(
        "([A-Za-z][A-Za-z0-9_-]{0,31})\\s*=\\s*([A-Za-z0-9]+):([^,\\[\\]]+?)(?:\\[([^\\]]*)\\])?",
    )
    private val metaPair = Regex("([A-Za-z][A-Za-z0-9_-]{0,31})\\s*=\\s*([A-Za-z0-9_./-]{1,64})")

    fun parseMeta(raw: String?): Map<String, String> {
        if (raw.isNullOrBlank()) return emptyMap()
        val out = linkedMapOf<String, String>()
        for (part in raw.split(',')) {
            val trimmed = part.trim()
            if (trimmed.isEmpty()) continue
            val m = metaPair.matchEntire(trimmed) ?: return emptyMap()
            out[m.groupValues[1].lowercase()] = m.groupValues[2]
        }
        return out
    }

    fun parseInvoke(text: String): ParsedInvokeGoal? {
        val m = invokePattern.matchEntire(text.trim()) ?: return null
        val purpose = m.groupValues[1]
        val rawArgs = m.groupValues[2].trim()
        val outType = m.groupValues[3]
        val outMeta = parseMeta(m.groupValues[4])
        val scope = outMeta["scope"] ?: "general"
        val args = linkedMapOf<String, TypedArgument>()
        if (rawArgs.isNotEmpty()) {
            for (segment in splitTopLevelArgs(rawArgs)) {
                val am = argPattern.matchEntire(segment.trim()) ?: return null
                val name = am.groupValues[1]
                val typeTag = am.groupValues[2].lowercase()
                val value = am.groupValues[3].trim()
                val meta = parseMeta(am.groupValues[4])
                val programType = when (typeTag) {
                    "i64", "int64" -> "Int64"
                    "str", "string" -> "String"
                    "bool", "bool3" -> "Bool3"
                    "dec", "decimal" -> "Decimal"
                    else -> return null
                }
                if (name in args) return null
                args[name] = TypedArgument(
                    name = name,
                    value = value,
                    programType = programType,
                    semanticRole = meta["role"].orEmpty(),
                    unit = meta["unit"].orEmpty(),
                )
            }
        }
        val expectedOut = SemanticSlot(
            name = "result",
            programType = normalizeType(outType),
            semanticRole = outMeta["role"].orEmpty(),
            unit = outMeta["unit"].orEmpty(),
            scope = scope,
        )
        return ParsedInvokeGoal(purpose, args, expectedOut, scope)
    }

    /**
     * Parses both legacy X10 `compose p(a=i64:7) -> Bool3` and OA-FUSION-02 semantic-annotated
     * `compose p(a=i64:7[role=raw_temp,unit=celsius]) -> Bool3[role=alert,scope=thermal]`.
     */
    fun parseSemanticCompose(text: String): ParsedSemanticCompose? {
        val m = composePattern.matchEntire(text.trim()) ?: return null
        val purpose = m.groupValues[1]
        val rawArgs = m.groupValues[2].trim()
        val outType = m.groupValues[3]
        val outMeta = parseMeta(m.groupValues[4])
        val outScope = outMeta["scope"] ?: "general"

        val cleanArgs = mutableListOf<String>()
        val inputSem = linkedMapOf<String, SlotSemantics>()
        if (rawArgs.isNotEmpty()) {
            for (segment in splitTopLevelArgs(rawArgs)) {
                val am = argPattern.matchEntire(segment.trim()) ?: return null
                val name = am.groupValues[1]
                val typeTag = am.groupValues[2]
                val value = am.groupValues[3].trim()
                val meta = parseMeta(am.groupValues[4])
                cleanArgs += "$name=$typeTag:$value"
                val slot = SlotSemantics(
                    role = meta["role"].orEmpty(),
                    unit = meta["unit"].orEmpty(),
                    scope = meta["scope"] ?: outScope,
                )
                if (slot.isDeclared()) inputSem[name] = slot
            }
        }
        val outSlot = SlotSemantics(
            role = outMeta["role"].orEmpty(),
            unit = outMeta["unit"].orEmpty(),
            scope = outScope,
        )
        val profile = TypedSemanticProfile(inputSem, outSlot).takeIf { it.isDeclared() }
        val normalized = "compose $purpose(${cleanArgs.joinToString(",")}) -> $outType"
        return ParsedSemanticCompose(normalized, purpose, profile)
    }

    private fun normalizeType(raw: String): String = when (raw.lowercase()) {
        "int64", "i64" -> "Int64"
        "string", "str" -> "String"
        "bool3", "bool" -> "Bool3"
        "decimal", "dec" -> "Decimal"
        else -> raw
    }

    /** Splits comma-separated arguments while preserving commas inside `[role=...,unit=...]`. */
    private fun splitTopLevelArgs(text: String): List<String> {
        val parts = mutableListOf<String>()
        val current = StringBuilder()
        var bracketDepth = 0
        for (ch in text) {
            when (ch) {
                '[' -> { bracketDepth++; current.append(ch) }
                ']' -> { bracketDepth = (bracketDepth - 1).coerceAtLeast(0); current.append(ch) }
                ',' -> if (bracketDepth == 0) {
                    parts += current.toString()
                    current.clear()
                } else current.append(ch)
                else -> current.append(ch)
            }
        }
        if (current.isNotEmpty()) parts += current.toString()
        return parts
    }
}
