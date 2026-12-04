// Gemini 4 Neon, 2026-12-04. Internal provider descriptor helper encapsulated inside oa.fusion.providers.internal.
package oa.fusion.providers.internal

import oa.fusion.contract.MechanismProvider

internal object ProviderDescriptorFormatter {
    fun summarize(providers: List<MechanismProvider>): List<String> =
        providers.sortedWith(compareBy<MechanismProvider> { it.priority }.thenBy { it.providerId }).map { p ->
            "${p.providerId}|mech=${p.mechanismId}|ver=${p.version}|prio=${p.priority}|domains=${p.supportedDomains.sorted().joinToString(",")}"
        }
}
