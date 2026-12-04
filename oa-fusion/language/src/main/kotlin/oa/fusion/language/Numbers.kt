// Codex, 2026-12-04. Translate bounded Mandarin numeric surfaces to exact quantities.
package oa.fusion.language

import java.math.BigInteger
import java.text.Normalizer

internal object Numbers {
    private val han = mapOf('零' to 0,'〇' to 0,'一' to 1,'二' to 2,'两' to 2,'三' to 3,'四' to 4,
        '五' to 5,'六' to 6,'七' to 7,'八' to 8,'九' to 9)
    private val small = mapOf('十' to 10, '百' to 100, '千' to 1000)
    private val large = mapOf('万' to BigInteger.valueOf(10_000), '亿' to BigInteger.valueOf(100_000_000))

    fun parse(raw: String): BigInteger? {
        val input = Normalizer.normalize(raw, Normalizer.Form.NFKC)
        if (input.isEmpty() || input.length > 64) return null
        if (input.all { it in '0'..'9' }) return input.toBigInteger()
        if (input.all { it in han }) return input.map { han.getValue(it) }.joinToString("").toBigInteger()
        if (input.any { it !in han && it !in small && it !in large }) return null
        var total = BigInteger.ZERO
        var section = 0
        var digit: Int? = null
        var priorSmall = 10_000
        var priorLarge: BigInteger? = null
        for ((index, char) in input.withIndex()) {
            val d = han[char]
            if (d != null) {
                if (digit != null && digit != 0) return null
                digit = d
                continue
            }
            val s = small[char]
            if (s != null) {
                if (s >= priorSmall || digit == 0 || (digit == null && !(index == 0 && s == 10))) return null
                section += (digit ?: 1) * s
                priorSmall = s
                digit = null
                continue
            }
            val l = large.getValue(char)
            section += digit ?: 0
            if (section <= 0 || (priorLarge != null && l >= priorLarge)) return null
            total = total.add(l.multiply(BigInteger.valueOf(section.toLong())))
            section = 0
            digit = null
            priorSmall = 10_000
            priorLarge = l
        }
        return total.add(BigInteger.valueOf((section + (digit ?: 0)).toLong()))
    }
}
