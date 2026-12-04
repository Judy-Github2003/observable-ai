// Codex, 2026-12-04. Independent evaluator entry point.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path

private fun path(value: String): Path = Path.of(value).toAbsolutePath().normalize()

private fun options(args: List<String>, permitted: Set<String>): Map<String,String> {
    require(args.size % 2 == 0)
    val result = args.chunked(2).associate { it.first() to it.last() }
    require(result.size * 2 == args.size && result.keys.all { it in permitted })
    return result
}

private val assetFlags = setOf("--lexical","--knowledge")
private fun assets(options: Map<String,String>) = assetFlags.flatMap { key ->
    options[key]?.let { listOf(key,path(it).toString()) }.orEmpty()
}
private fun timeout(options: Map<String,String>) = options["--timeout"]?.toLong()?.also { require(it>0) } ?: 60L
private fun switches(options: Map<String,String>) = options["--switches"]?.split(',')?.filter(String::isNotEmpty)?.toSet().orEmpty()

fun main(args: Array<String>) {
    when (val mode = args.firstOrNull()) {
        "prepare", "prepare-novel", "prepare-learning", "prepare-supplement" -> {
            require(args.size == 2) { "$mode <private-freeze-root>" }
            val root = path(args[1])
            when (mode) {
                "prepare" -> prepare(root)
                "prepare-novel" -> prepareNovel(root)
                "prepare-learning" -> prepareLearning(root)
                else -> prepareSupplement(root)
            }
        }
        "run" -> {
            require(args.size >= 5) { "run <java.exe> <runtime.jar> <freeze-root> <new-output> [--panels list] [--switches list] [--mechanisms file] [--timeout N] [--lexical PATH] [--knowledge PATH]" }
            val opts = options(args.drop(5),assetFlags + setOf("--panels","--switches","--mechanisms","--timeout"))
            val selected = opts["--panels"]?.split(',') ?: panels
            require(selected.isNotEmpty() && selected.distinct() == selected && selected.all { it in supportedPanels })
            val readPublicIds = opts["--mechanisms"]?.let { Files.readAllLines(path(it),UTF_8) }?.filter(String::isNotBlank)
                ?: (formal + language + experimentalGroups.values.flatten()).distinct()
            launchMatrix(path(args[1]),path(args[2]),path(args[3]),path(args[4]), selected,switches(opts),
                timeout(opts),assets(opts),readPublicIds)
        }
        "compare" -> {
            require(args.size >= 6) { "compare <java.exe> <baseline.jar> <candidate.jar> <frozen-01> <new-output> [--timeout N] [--lexical PATH] [--knowledge PATH]" }
            val opts = options(args.drop(6),assetFlags + "--timeout")
            compareFrozen(path(args[1]),path(args[2]),path(args[3]),path(args[4]),path(args[5]),timeout(opts),assets(opts))
        }
        "learn" -> {
            require(args.size >= 5) { "learn <java.exe> <candidate.jar> <learning-freeze> <new-output> [--switches list] [--timeout N] [--lexical PATH] [--knowledge PATH]" }
            val opts = options(args.drop(5),assetFlags + setOf("--switches","--timeout"))
            launchLearning(path(args[1]),path(args[2]),path(args[3]),path(args[4]),timeout(opts),assets(opts),switches(opts))
        }
        else -> error("Use prepare, prepare-novel, prepare-learning, prepare-supplement, run, compare, or learn")
    }
}
