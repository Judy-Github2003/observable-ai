// Codex, 2026-12-04. Reuse SD02 to generalize two hash-pinned active B0 programs and execute reconstructed calls.
package oa.fusion.kernel

import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import logic.capability.CapType
import logic.capability.CapValue
import logic.capability.CapabilityDefinition
import logic.capability.CapabilityInterpreter
import logic.capability.CapabilityTypeChecker
import logic.capability.EvalBudget
import logic.capability.EvalResult
import logic.capability.Expr
import logic.capability.InMemoryResolver
import logic.capability.SqliteCapabilityRegistry
import logic.capability.countNodes
import logic.e3.pack02.SD02AntiUnify
import logic.e3.pack02.SD02VerifiedSource

data class StructuralUse(
    val status: String,
    val value: Boolean? = null,
    val reason: String = "",
    val patternHash: String = "",
    val sourceRuleHashes: List<String> = emptyList(),
    val evidence: List<String> = emptyList(),
    val sourceRefs: List<String> = emptyList(),
)

object HistoricalStructuralLearning {
    private const val ref = "f57bb6962acf372322a605d7e4f525424fedc82d:src/main/kotlin/logic/e3/pack02/SD02.kt#SD02AntiUnify.generalize"

    /**
     * The two independently verified source programs supply substitutions for a temporary shared macro.
     * Scope stays that of the chosen source rule. There is no promotion to a wider persistent program.
     */
    fun use(
        dbPath: Path,
        sources: List<DiscoverableRule>,
        chosen: DiscoverableRule,
        fields: Map<String, String>,
        maxNodes: Int = 64,
    ): StructuralUse {
        if (!Files.isRegularFile(dbPath, LinkOption.NOFOLLOW_LINKS)) return StructuralUse("NOT_APPLICABLE", reason = "no_snapshot")
        return SqliteCapabilityRegistry(dbPath.toAbsolutePath().normalize(), fusionState = true).use {
            use(it, sources, chosen, fields, maxNodes)
        }
    }

    internal fun use(
        registry: SqliteCapabilityRegistry,
        sources: List<DiscoverableRule>,
        chosen: DiscoverableRule,
        fields: Map<String, String>,
        maxNodes: Int = 64,
    ): StructuralUse {
        if (sources.size != 2 || sources.map { it.id to it.version }.distinct().size != 2 ||
            chosen !in sources || maxNodes !in 1..128 || fields.keys != chosen.schema.keys ||
            fields.any { (name, value) -> value !in chosen.schema.getValue(name) }
        ) return StructuralUse("REJECTED", reason = "requires_two_distinct_scoped_sources")

        val definitions = sources.map { rule ->
            val inspected = registry.inspect(rule.id, rule.version)
            val definition = inspected.definition
            val version = registry.readActivation(rule.id, rule.version)
            val evidenceRun = version?.let { registry.readVerificationRun(it.verificationRunId) }
            if (!inspected.ok || inspected.contentHash != rule.contentHash || definition == null ||
                version?.contentHash != rule.contentHash || evidenceRun?.verdict != "pass" ||
                evidenceRun.capabilityId != rule.id || evidenceRun.capabilityVersion != rule.version ||
                evidenceRun.contentHash != rule.contentHash || registry.readRevocation(rule.id, rule.version) != null
            ) return StructuralUse("NOT_APPLICABLE", reason = "source_inactive_or_unpinned")
            if (definition.inputs != rule.schema.mapValues { CapType.Str } || definition.output != CapType.Bool3 ||
                countNodes(definition.body) > maxNodes
            ) return StructuralUse("NOT_APPLICABLE", reason = "incompatible_contract_or_node_budget")
            // The local reconstruction intends to stay inside the active source's own B0 expression.
            definition to SD02VerifiedSource(
                sourceId = "${rule.id}@${rule.version}",
                version = rule.version,
                contentHash = rule.contentHash,
                body = definition.body,
                inputTypes = definition.inputs,
                validationScope = "PINNED_SCOPE",
                evidenceIds = listOf(version.verificationRunId),
            )
        }

        val verified = definitions.map { it.second }
        val pattern = SD02AntiUnify.generalize(verified)
        fun reject(reason: String) = StructuralUse(
            "NOT_APPLICABLE", reason = reason, sourceRuleHashes = sources.map { it.contentHash },
            evidence = verified.flatMap { it.evidenceIds }, sourceRefs = listOf(ref),
        )
        if (pattern.degenerate || !pattern.reconstructionOk) return reject(pattern.rejectReason ?: "source_reconstruction_mismatch")
        val combined = pattern.holes + pattern.freeArgs
        val signature = combined.associate { it.id to it.expectedType }
        if (signature.size != combined.size || countNodes(pattern.pattern) > maxNodes) return reject("invalid_generalized_pattern")

        val selected = definitions[sources.indexOf(chosen)].first
        val substitutions = pattern.substitutionsBySource.getValue("${chosen.id}@${chosen.version}")
        val macro = CapabilityDefinition("oa.fusion.sd02.macro", 1, signature, CapType.Bool3, pattern.pattern)
        val expression = Expr.Call(
            macro.id, macro.version, macro.contentHash(),
            signature.mapValues { (key, type) -> substitutions[key] ?: Expr.Arg(key, type) },
        )
        val caller = CapabilityDefinition("oa.fusion.sd02.call", 1, selected.inputs, CapType.Bool3, expression)
        // An in-memory library does not silently resolve revoked or unrelated stored callees.
        val resolver = InMemoryResolver(listOf(macro))
        if (!CapabilityTypeChecker(resolver).check(caller).ok) return reject("invalid_generalized_macro_call")
        val args = fields.mapValues { EvalResult.Known(CapValue.Str(it.value)) }
        val value = CapabilityInterpreter(resolver).execute(caller, args, EvalBudget(maxSteps = 512, maxCallDepth = 4))
        val known = (value as? EvalResult.Known)?.value as? CapValue.Bool ?: return reject("unknown_generalized_execution")
        return StructuralUse(
            "KNOWN", known.value, patternHash = macro.contentHash(),
            sourceRuleHashes = sources.map { it.contentHash }, evidence = verified.flatMap { it.evidenceIds },
            sourceRefs = listOf(ref),
        )
    }
}
