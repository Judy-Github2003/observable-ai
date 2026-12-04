// Codex, 2026-12-04. Adapt the E3 authenticated execution-fact path to the isolated OA registry.
package oa.fusion.kernel

import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import logic.capability.CanonicalJson
import logic.capability.CapValue
import logic.capability.CapabilityExecutionService
import logic.capability.EvalBudget
import logic.capability.EvalResult
import logic.capability.SqliteCapabilityRegistry
import logic.capability.sha256

class ExecutedEvidence internal constructor(
    val id: String,
    val version: Int,
    val capabilityHash: String,
    val inputDigest: String,
    val executionDigest: String,
    val sourceRef: String,
)

/**
 * A typed adaptation of ExecutionFactAdapter.fromExecution. Callers cannot supply a result to sign;
 * the adapter executes the exact live capability itself and binds the evidence to its argument digest.
 */
object HistoricalExecutionEvidence {
    const val source = "f57bb6962acf372322a605d7e4f525424fedc82d:src/main/kotlin/logic/e3/pack02/ExecutionFactAdapter.kt#fromExecution"

    fun issue(dbPath: Path, rule: DiscoverableRule, fields: Map<String, String>): ExecutedEvidence? {
        if (!Files.isRegularFile(dbPath, LinkOption.NOFOLLOW_LINKS)) return null
        return SqliteCapabilityRegistry(dbPath.toAbsolutePath().normalize(), fusionState = true).use {
            issue(it, rule, fields)
        }
    }

    internal fun issue(
        registry: SqliteCapabilityRegistry,
        rule: DiscoverableRule,
        fields: Map<String, String>,
    ): ExecutedEvidence? {
        val inputs = fields.toSortedMap()
        if (inputs.keys != rule.schema.keys || inputs.any { (name, value) -> value !in rule.schema.getValue(name) }) {
            return null
        }
        val resolved = registry.inspect(rule.id, rule.version)
        if (!resolved.ok || resolved.contentHash != rule.contentHash) return null
        val executed = CapabilityExecutionService(registry).executeActive(
            rule.id,
            rule.version,
            inputs.mapValues { EvalResult.Known(CapValue.Str(it.value)) },
            EvalBudget(maxSteps = 10_000),
        )
        if (!executed.ok || executed.result != EvalResult.Known(CapValue.Bool(true))) return null
        val body = inputs.entries.joinToString(",", "{", "}") { (field, value) ->
            CanonicalJson.string(field) + ":" + CanonicalJson.string(value)
        }
        val digest = sha256(body)
        val execution = sha256(listOf(rule.id, rule.version.toString(), rule.contentHash, digest).joinToString("\n"))
        return ExecutedEvidence(rule.id, rule.version, rule.contentHash, digest, execution, source)
    }
}
