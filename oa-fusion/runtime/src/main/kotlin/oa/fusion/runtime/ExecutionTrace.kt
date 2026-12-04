// Codex, 2026-12-04. Use occurrence IDs for graph edges and retain separate semantic content hashes.
package oa.fusion.runtime

data class TraceEvent(val runId: String, val sequence: Int, val mechanism: String, val version: String,
                      val event: String, val inputs: List<String>, val output: String, val reason: String,
                      val operationId: String = "", val parentOperationId: String = "",
                      val producerRefs: List<String> = emptyList(), val outputRef: String = "",
                      val contentSha256: String = "")

internal class ExecutionTrace(private val runId: String, private val observe: (TraceEvent) -> Unit) {
    private data class Occurrence(val operation: String, val output: String)

    private val latest = mutableMapOf<String, Occurrence>()
    private var sequence = 0
    private var parent = ""

    /** The supplied aliases identify values local to the caller. Edges resolve only to prior executions. */
    fun emit(mechanism: String, event: String, inputs: List<String> = emptyList(), output: String = "",
             reason: String = "", content: String = output, version: String = "oa-fusion-01r-v1"): String {
        if (event != "PRODUCED" && output.isNotEmpty()) {
            // A failure disposition and the resulting error/unknown artifact are different facts.
            emit(mechanism, event, inputs, reason = reason, version = version)
            return emit(mechanism, "PRODUCED", inputs, output, "OUTCOME_OF_$event|$reason", content, version)
        }
        sequence++
        val operation = "$runId/op/$sequence"
        val result = if (output.isEmpty()) "" else "$runId/out/$sequence"
        val uniqueInputs = inputs.distinct()
        val predecessors = uniqueInputs.map { latest[it] }
        val stable = if (result.isBlank()) "" else content.substringAfterLast(':').takeIf {
            it.length == 64 && it.all { c -> c in '0'..'9' || c in 'a'..'f' }
        } ?: artifactId("content", content).substringAfter(':')
        val inputRefs = uniqueInputs.zip(predecessors).map { (alias, source) ->
            source?.output ?: "unresolved/" + artifactId("reference", alias).substringAfter(':')
        }
        if (result.isNotEmpty()) latest[output] = Occurrence(operation, result)
        observe(TraceEvent(runId, sequence, mechanism, version, event, inputRefs, result, reason,
            operation, parent, predecessors.mapNotNull { it?.operation }, result, stable))
        return operation
    }

    fun <T> within(mechanism: String, inputs: List<String>, reason: String = "", body: () -> T): T {
        val prior = parent
        parent = emit(mechanism, "INVOKED", inputs, reason = reason)
        try {
            return body()
        } finally {
            parent = prior
        }
    }
}

internal const val traceHeader = "run_id\tseq\tmechanism\tversion\tevent\tinputs\toutput\treason\toperation_id\tparent_operation_id\tproducer_refs\toutput_ref\tcontent_sha256"

internal fun TraceEvent.wire(): String = listOf(runId, sequence.toString(), mechanism, version, event,
    inputs.joinToString(","), output, reason, operationId, parentOperationId, producerRefs.joinToString(","),
    outputRef, contentSha256).joinToString("\t", transform = ::escaped)
