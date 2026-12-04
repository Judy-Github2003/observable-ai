// Gemini 4 Neon, 2026-12-04. Internal Spring Modulith architecture report formatter encapsulated in oa.fusion.spring.internal.
package oa.fusion.spring.internal

import org.springframework.modulith.core.ApplicationModules
import org.springframework.modulith.core.DependencyDepth

internal object ModulithReportRenderer {
    fun renderModuleGraph(modules: ApplicationModules): String = buildString {
        appendLine("=== OA-FUSION-02 SPRING MODULITH VERIFIED MODULE GRAPH ===")
        val sorted = modules.stream().toList().sortedBy { it.identifier.toString() }
        appendLine("module_count=${sorted.size}")
        for (mod in sorted) {
            val directDeps = mod.getDirectDependencies(modules)
                .uniqueModules()
                .map { it.identifier.toString() }
                .sorted()
                .toList()
            val allDeps = mod.getDependencies(modules, DependencyDepth.ALL)
                .uniqueModules()
                .map { it.identifier.toString() }
                .sorted()
                .toList()
            appendLine("module\t${mod.identifier}\tbase=${mod.basePackage.name}\tdirect_deps=${directDeps.joinToString(",")}\tall_deps=${allDeps.joinToString(",")}")
        }
        appendLine("=== FULL MODULITH DESCRIPTION ===")
        append(modules.toString())
    }
}
