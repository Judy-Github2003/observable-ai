// Codex, 2026-12-04. Independent evaluator entry point.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path

fun main(args: Array<String>) {
    when (args.firstOrNull()) {
        "prepare" -> {
            require(args.size == 2) { "prepare <private-freeze-root>" }
            prepare(Path.of(args[1]).toAbsolutePath().normalize())
        }
        "run" -> {
            require(args.size >= 5 && args.size % 2 == 1) { "run <java.exe> <runtime.jar> <freeze-root> <new-output> [--panels G0,G1,G2] [--switches list] [--mechanisms file] [--timeout N] [--lexical PATH] [--knowledge PATH]" }
            val options = args.drop(5).chunked(2).associate { it[0] to it[1] }
            require(options.keys.all { it in setOf("--panels", "--switches", "--mechanisms", "--timeout", "--lexical", "--knowledge") })
            val selected = options["--panels"]?.split(',') ?: panels
            require(selected.isNotEmpty() && selected.distinct() == selected && selected.all { it in panels })
            val readPublicIds = options["--mechanisms"]?.let { Files.readAllLines(Path.of(it), UTF_8) }?.filter { it.isNotBlank() }
                ?: (formal + language + experimentalGroups.values.flatten()).distinct()
            launchMatrix(Path.of(args[1]).toAbsolutePath(), Path.of(args[2]).toAbsolutePath(),
                Path.of(args[3]).toAbsolutePath(), Path.of(args[4]).toAbsolutePath(), selected,
                options["--switches"]?.split(',')?.filter { it.isNotEmpty() }?.toSet() ?: emptySet(),
                options["--timeout"]?.toLong()?.also { require(it > 0) } ?: 60L,
                listOf("--lexical", "--knowledge").flatMap { key -> options[key]?.let { listOf(key, Path.of(it).toAbsolutePath().toString()) }.orEmpty() },
                readPublicIds)
        }
        else -> error("Use prepare or run")
    }
}

