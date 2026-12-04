// Codex, 2026-12-04. Keep occurrence identity and content identity separate at language operations.
package oa.fusion.language

internal class LanguageTrace(private val observer: (LanguageStep) -> Unit) {
    private var ordinal = 0

    fun produce(mechanism: String, parents: List<String>, content: String, reason: String = ""): String {
        val occurrence = "language-occurrence-" + (++ordinal)
        observer(LanguageStep(mechanism,parents.distinct(),occurrence,"PRODUCED",content,reason))
        return occurrence
    }

    fun inspect(mechanism: String, disposition: String, parents: List<String>, reason: String) {
        observer(LanguageStep(mechanism,parents.distinct(),"",disposition,"",reason))
    }
}
