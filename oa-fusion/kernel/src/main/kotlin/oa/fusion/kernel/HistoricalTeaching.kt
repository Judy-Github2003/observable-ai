// Codex, 2026-12-04. Port the EL01 direct, structured, contrastive and variant teaching admissions.
package oa.fusion.kernel

import logic.capability.CanonicalJson
import logic.capability.sha256

enum class TeachingEdition { T0, T1, T2, T3 }

data class TeachingManifest(
    val id: String,
    val version: Int,
    val author: String,
    val source: String,
    val license: String,
    val programHash: String,
    val schema: Map<String, List<String>>,
    val dependencies: Map<String, String> = emptyMap(),
    val contrast: List<LearningExample> = emptyList(),
    val variants: List<LearningExample> = emptyList(),
)

data class TeachingAdmission(
    val status: String,
    val edition: TeachingEdition,
    val reason: String = "",
    val manifestHash: String = "",
    val author: String = "",
    val source: String = "",
    val license: String = "",
    val checked: Int = 0,
    val failedExamples: List<String> = emptyList(),
    val sources: List<String> = emptyList(),
)

/** Admission prepares a new candidate and source receipt. Historical verification and activation remain independent. */
object HistoricalTeaching {
    private const val base = "25fbac1a716ab80699c84d19ca768d1bcb952c4a:experiments/executable-learning-01/elu/"
    private val refs = listOf("${base}teaching.py#Arm.teach_one", "${base}contracts.py#Unit.record", "${base}contracts.py#validate")
    private val identity = Regex("[A-Za-z][A-Za-z0-9_.:-]{2,95}")
    private val field = Regex("[A-Za-z_][A-Za-z0-9_]{0,31}")
    private val sha = Regex("[a-f0-9]{64}")

    fun admit(
        edition: TeachingEdition,
        manifest: TeachingManifest,
        activeDependencies: Map<String, String>,
        predict: (Map<String, String>) -> Boolean?,
    ): TeachingAdmission {
        fun receipt(status: String, reason: String, hash: String = "", count: Int = 0, failed: List<String> = emptyList()) =
            TeachingAdmission(
                status, edition, reason, hash, manifest.author, manifest.source, manifest.license, count, failed, refs,
            )

        // A direct edition still carries the same artifact identity and source pin.
        if (!identity.matches(manifest.id) || manifest.version < 1 || !sha.matches(manifest.programHash) ||
            manifest.dependencies.size > 16 || manifest.dependencies.any { (id, hash) ->
                id == manifest.id || !identity.matches(id) || !sha.matches(hash)
            }
        ) return receipt("REJECTED_CONTRACT", "invalid_teaching_identity")
        if (manifest.dependencies.any { (id, hash) -> activeDependencies[id] != hash }) {
            return receipt("DEFERRED_DEPENDENCY", "missing_or_mismatched_dependency")
        }
        if (manifest.author.isBlank() || manifest.author.length > 128 || manifest.license.isBlank() ||
            manifest.license.length > 128 || manifest.source !in setOf("synthetic_original", "teacher_authored")
        ) return receipt("REJECTED_CONTRACT", "missing_teaching_provenance")

        val reviewed = if (edition == TeachingEdition.T3) manifest.contrast + manifest.variants else manifest.contrast
        if (edition != TeachingEdition.T0 && (manifest.schema.size !in 1..8 || manifest.schema.any { (key, values) ->
                !field.matches(key) || values.size !in 1..16 || values.distinct() != values ||
                    values.any { it.isBlank() || it.length > 96 }
            } || reviewed.size > 128 || reviewed.map { it.id }.distinct().size != reviewed.size ||
                reviewed.any { item ->
                    item.id.isBlank() || item.id.length > 128 || item.fields.keys != manifest.schema.keys ||
                        item.fields.any { (key, value) -> value !in manifest.schema.getValue(key) }
                })
        ) return receipt("REJECTED_CONTRACT", "invalid_typed_teaching_examples")

        val hash = manifestHash(manifest, reviewed)
        if (edition == TeachingEdition.T0 || edition == TeachingEdition.T1) return receipt("ADMITTED", "", hash)
        if (manifest.contrast.map { it.expected }.toSet() != setOf(true, false)) {
            return receipt("REJECTED_MISSING_VISIBLE_CONTRAST", "positive_and_negative_required", hash)
        }
        val failed = reviewed.filter { predict(it.fields) != it.expected }.map { it.id }
        return if (failed.isEmpty()) receipt("ADMITTED", "", hash, reviewed.size)
        else receipt("REJECTED_CONTRAST", "candidate_does_not_reproduce_visible_examples", hash, reviewed.size, failed)
    }

    private fun manifestHash(manifest: TeachingManifest, tested: List<LearningExample>): String {
        fun tuple(items: Iterable<String>) = items.joinToString(",", "[", "]") { CanonicalJson.string(it) }
        return sha256(buildString {
            appendLine(tuple(listOf(manifest.id, manifest.version.toString(), manifest.author, manifest.source, manifest.license, manifest.programHash)))
            for ((dependency, hash) in manifest.dependencies.toSortedMap()) appendLine(tuple(listOf(dependency, hash)))
            for ((name, values) in manifest.schema.toSortedMap()) appendLine(tuple(listOf(name) + values.sorted()))
            for (sample in tested.sortedBy { it.id }) {
                appendLine(tuple(listOf(sample.id, sample.expected.toString()) + sample.fields.toSortedMap().entries.flatMap {
                    listOf(it.key, it.value)
                }))
            }
        })
    }
}
