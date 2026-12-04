// Codex, 2026-12-04. Wire stable CLI services into a standalone, non-networked Spring shell.
package oa.fusion.spring

import oa.fusion.runtime.RuntimeCommand
import org.springframework.boot.Banner
import org.springframework.boot.WebApplicationType
import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.builder.SpringApplicationBuilder
import org.springframework.context.annotation.Bean
import org.springframework.modulith.core.ApplicationModules
import kotlin.system.exitProcess

@SpringBootApplication(proxyBeanMethods = false)
class FusionBoot {
    @Bean
    fun runtimeCommand(): RuntimeCommand = RuntimeCommand()
}

fun main(args: Array<String>) {
    if (args.contentEquals(arrayOf("verify-modules"))) {
        val modules = ApplicationModules.of("oa.fusion")
        modules.verify()
        println(modules)
        return
    }
    val exit = SpringApplicationBuilder(FusionBoot::class.java)
        .web(WebApplicationType.NONE)
        .bannerMode(Banner.Mode.OFF)
        .logStartupInfo(false)
        .run()
        .use { it.getBean(RuntimeCommand::class.java).execute(args) }
    exitProcess(exit)
}