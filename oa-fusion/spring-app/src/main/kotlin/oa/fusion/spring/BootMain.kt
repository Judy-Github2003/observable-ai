// Codex, 2026-12-04. Wire stable CLI services into a standalone, non-networked Spring shell.
// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P2: real Spring DI container managing MechanismProvider beans,
// UnifiedCapabilityNetwork, post-commit lifecycle events/consumers, and verified multi-module Modulith boundaries.
package oa.fusion.spring

import oa.fusion.contract.CapabilityLifecyclePublisher
import oa.fusion.contract.InvocationObserver
import oa.fusion.contract.MechanismProvider
import oa.fusion.observation.SpringInvocationMetricsObserver
import oa.fusion.observation.SpringLifecycleEventBridge
import oa.fusion.observation.SpringLifecycleEventListeners
import oa.fusion.providers.ProviderCatalogView
import oa.fusion.runtime.FdaLifecycleAuditLog
import oa.fusion.runtime.RuntimeCommand
import oa.fusion.runtime.UnifiedCapabilityNetwork
import oa.fusion.runtime.VersionedDiscoveryCache
import oa.fusion.spring.internal.ModulithReportRenderer
import org.springframework.boot.Banner
import org.springframework.boot.WebApplicationType
import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.builder.SpringApplicationBuilder
import org.springframework.context.annotation.Bean
import org.springframework.modulith.core.ApplicationModules
import kotlin.system.exitProcess

@SpringBootApplication(
    scanBasePackages = ["oa.fusion.observation", "oa.fusion.providers", "oa.fusion.spring"],
    proxyBeanMethods = false,
)
class FusionBoot {
    @Bean
    fun unifiedCapabilityNetwork(
        providers: List<MechanismProvider>,
        discoveryCache: VersionedDiscoveryCache,
        invocationObserver: InvocationObserver,
    ): UnifiedCapabilityNetwork = UnifiedCapabilityNetwork(providers, discoveryCache, invocationObserver)

    @Bean
    fun runtimeCommand(
        providers: List<MechanismProvider>,
        discoveryCache: VersionedDiscoveryCache,
        lifecycleAudit: FdaLifecycleAuditLog,
        lifecyclePublisher: CapabilityLifecyclePublisher,
        invocationObserver: InvocationObserver,
    ): RuntimeCommand = RuntimeCommand(
        providers = providers,
        discoveryCache = discoveryCache,
        lifecycleAudit = lifecycleAudit,
        lifecyclePublisher = lifecyclePublisher,
        invocationObserver = invocationObserver,
        hostKind = "SPRING_MODULITH_HOST",
    )
}

fun main(args: Array<String>) {
    if (args.contentEquals(arrayOf("verify-modules"))) {
        val modules = ApplicationModules.of("oa.fusion")
        modules.verify()
        println(ModulithReportRenderer.renderModuleGraph(modules))
        return
    }
    // Extract optional Spring property overrides (e.g. --oa.providers.extension.enabled=false) cleanly
    // without passing Spring-only flags into pure-Kotlin RuntimeCommand.
    val springProps = args.filter { it.startsWith("--oa.") }.toTypedArray()
    val commandArgs = args.filterNot { it.startsWith("--oa.") }.toTypedArray()

    val exit = SpringApplicationBuilder(FusionBoot::class.java)
        .web(WebApplicationType.NONE)
        .bannerMode(Banner.Mode.OFF)
        .logStartupInfo(false)
        .run(*springProps)
        .use { ctx ->
            if (commandArgs.contentEquals(arrayOf("inspect-beans"))) {
                val providers = ctx.getBeansOfType(MechanismProvider::class.java)
                val catalog = ctx.getBean(ProviderCatalogView::class.java)
                val bridge = ctx.getBean(SpringLifecycleEventBridge::class.java)
                val listeners = ctx.getBean(SpringLifecycleEventListeners::class.java)
                val metrics = ctx.getBean(SpringInvocationMetricsObserver::class.java)
                val network = ctx.getBean(UnifiedCapabilityNetwork::class.java)
                println("spring_context=ACTIVE\tweb_type=NONE\tprovider_beans=${providers.size}\tnetwork_providers=${network.providers().size}")
                providers.toSortedMap().forEach { (beanName, provider) ->
                    println("bean_provider\t$beanName\t${provider.providerId}\t${provider.mechanismId}\tdomains=${provider.supportedDomains.sorted().joinToString(",")}")
                }
                catalog.descriptions().forEach { println("catalog\t$it") }
                println("lifecycle_bridge\tpublished=${bridge.publishedCount()}\tspring_deliveries=${listeners.springDeliveries()}")
                metrics.reportLines().forEach { println(it) }
                0
            } else {
                val code = ctx.getBean(RuntimeCommand::class.java).execute(commandArgs)
                if (commandArgs.firstOrNull() == "lifecycle-check") {
                    val bridge = ctx.getBean(SpringLifecycleEventBridge::class.java)
                    val listeners = ctx.getBean(SpringLifecycleEventListeners::class.java)
                    val metrics = ctx.getBean(SpringInvocationMetricsObserver::class.java)
                    println("spring_lifecycle\tpublished=${bridge.publishedCount()}\tspring_deliveries=${listeners.springDeliveries()}")
                    metrics.reportLines().forEach { println(it) }
                }
                code
            }
        }
    exitProcess(exit)
}
