// Codex, 2026-12-04. Port the FDA1 consumer that routes localized evidence to a bounded lesson.
package oa.fusion.kernel

data class EbpDecision(
    val stage: String,
    val destination: String,
    val evidenceRefs: List<String>,
    val sourceRefs: List<String>,
    val schemaVersion: String = "fda.ebp.v1",
    val privacy: String = "LOCAL_ONLY",
)

object HistoricalEbp {
    private const val source = "f57bb6962acf372322a605d7e4f525424fedc82d:research/failure-diagnosis-01/fda/consumers.py#ebp_route"

    /** Route the failure evidence to an alternative without making a capability or state change itself. */
    fun route(
        stage: String,
        observed: Boolean?,
        correctPathObserved: Boolean?,
        complete: Boolean?,
        localReference: Boolean?,
        differentiable: Boolean? = null,
        collision: Boolean? = null,
        refs: List<String> = emptyList(),
    ): EbpDecision {
        require(stage.isNotBlank() && stage.length <= 96 && refs.size <= 256 &&
            refs.all { it.isNotBlank() && it.length <= 256 }) { "invalid_ebp_evidence" }
        val destination = when {
            observed != true || refs.isEmpty() || correctPathObserved == null -> "OBSERVE_STAGE"
            !correctPathObserved -> if (complete == true && localReference == true) "TEACH_CANDIDATE_OR_CONTRACT"
                else "DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE"
            collision == true -> "REVIEW_FEATURE_REPRESENTATION"
            localReference == true && differentiable == true -> "REVIEW_LOCAL_SUPERVISION"
            else -> "VERIFY_REFERENCE_AND_SCORE_PATH"
        }
        return EbpDecision(stage, destination, refs.toList(), listOf(source))
    }
}
