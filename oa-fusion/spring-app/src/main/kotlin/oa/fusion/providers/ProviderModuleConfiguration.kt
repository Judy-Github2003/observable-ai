// Gemini 4 Neon, 2026-12-04. Spring Modulith providers module:
// Registers each real core MechanismProvider as an explicit Spring @Bean collected by DI container.
// ExtensionProviderConfiguration registers the generic A2 test provider purely via Spring bean wiring,
// proving extensibility with zero edits to UnifiedCapabilityNetwork or UnifiedRuntime.
package oa.fusion.providers

import oa.fusion.contract.MechanismProvider
import oa.fusion.kernel.DmrvStrategyProvider
import oa.fusion.kernel.FormalCalculationProvider
import oa.fusion.kernel.GenericRangeNormalizationProvider
import oa.fusion.kernel.IocDerivationProvider
import oa.fusion.kernel.PgInductionProvider
import oa.fusion.providers.internal.ProviderDescriptorFormatter
import oa.fusion.runtime.B0CapabilityProvider
import oa.fusion.runtime.DiagnosticHookProvider
import oa.fusion.runtime.SemanticLanguageProvider
import oa.fusion.runtime.X09StatefulStrategyProvider
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration

/** Public API view exposed by oa.fusion.providers module for inspection and audit receipts. */
class ProviderCatalogView(private val providers: List<MechanismProvider>) {
    fun count(): Int = providers.size
    fun descriptions(): List<String> = ProviderDescriptorFormatter.summarize(providers)
}

@Configuration(proxyBeanMethods = false)
class CoreProvidersConfiguration {
    @Bean
    fun b0CapabilityProvider(): MechanismProvider = B0CapabilityProvider()

    @Bean
    fun x09StatefulStrategyProvider(): MechanismProvider = X09StatefulStrategyProvider()

    @Bean
    fun iocDerivationProvider(): MechanismProvider = IocDerivationProvider()

    @Bean
    fun pgInductionProvider(): MechanismProvider = PgInductionProvider()

    @Bean
    fun dmrvStrategyProvider(): MechanismProvider = DmrvStrategyProvider()

    @Bean
    fun semanticLanguageProvider(): MechanismProvider = SemanticLanguageProvider()

    @Bean
    fun diagnosticHookProvider(): MechanismProvider = DiagnosticHookProvider()

    @Bean
    fun formalCalculationProvider(): MechanismProvider = FormalCalculationProvider()

    @Bean
    fun providerCatalogView(providers: List<MechanismProvider>): ProviderCatalogView =
        ProviderCatalogView(providers)
}

/**
 * Host-level extension configuration for OA-FUSION-02 A2 extensibility proof.
 * Adding or toggling this bean requires ZERO edits to central dispatch or runtime routing.
 */
@Configuration(proxyBeanMethods = false)
class ExtensionProviderConfiguration {
    @Bean
    @ConditionalOnProperty(name = ["oa.providers.extension.enabled"], havingValue = "true", matchIfMissing = true)
    fun genericRangeNormalizationProvider(): MechanismProvider = GenericRangeNormalizationProvider()
}
