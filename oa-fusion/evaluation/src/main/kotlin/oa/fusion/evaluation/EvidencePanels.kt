// Codex, 2026-12-04. Independent panel generation and TSV contract for OA-FUSION-01.
package oa.fusion.evaluation

import java.math.BigInteger
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption.CREATE_NEW
import java.security.MessageDigest
import java.util.SplittableRandom
import kotlin.io.path.createDirectories

internal data class Case(val id: String, val domain: String, val request: String, val group: String,
                         val cluster: String, val expected: String, val value: String)
internal val panels = listOf("G0", "G1", "G2", "D")
internal val novelPanels = listOf("N0","N1","N2","ND")
internal val supportedPanels = panels + novelPanels + "H"
internal val domains = listOf("MATH", "LOGIC", "CODE", "SEMANTIC")
internal val predictionHeader = listOf("id", "domain", "status", "value", "reason", "elapsed_ns")
internal val traceHeader = listOf("run_id", "seq", "mechanism", "version", "event", "inputs", "output", "reason")
internal val occurrenceTraceHeader = traceHeader + listOf("operation_id", "parent_operation_id", "producer_refs", "output_ref", "content_sha256")
internal val inputHeader = listOf("id", "domain", "args")
internal val goldHeader = listOf("id", "domain", "group", "cluster", "expected", "value")
internal val freezeHeader = listOf("panel", "n", "input_sha256", "gold_sha256", "no_commit")

internal fun writeTsv(path: Path, header: List<String>, rows: Sequence<List<Any?>>, frozen: Boolean = false) {
    path.parent.createDirectories()
    val writer = if (frozen) Files.newBufferedWriter(path, UTF_8, CREATE_NEW) else Files.newBufferedWriter(path, UTF_8)
    writer.use { out ->
        out.appendLine(header.joinToString("\t"))
        rows.forEach { row ->
            require(row.size == header.size) { "TSV row length differs from header for $path" }
            out.appendLine(row.joinToString("\t") { cell ->
                val text = cell?.toString().orEmpty()
                require('\n' !in text && '\r' !in text && '\t' !in text) { "TSV cell has a line separator" }
                text
            })
        }
    }
}

internal fun readTsv(path: Path, header: List<String>): List<List<String>> =
    Files.newBufferedReader(path, UTF_8).useLines { lines ->
        val iterator = lines.iterator()
        require(iterator.hasNext() && iterator.next().removePrefix("\uFEFF").split('\t') == header) { "Wire header mismatch: $path" }
        iterator.asSequence().mapIndexed { index, line ->
            line.split('\t').also { require(it.size == header.size) { "Bad TSV width ${index + 2} in $path" } }
        }.toList()
    }

internal fun sha256(path: Path): String {
    val hash = MessageDigest.getInstance("SHA-256")
    Files.newInputStream(path).use { input ->
        val buffer = ByteArray(65536)
        while (true) {
            val count = input.read(buffer)
            if (count == -1) break
            hash.update(buffer, 0, count)
        }
    }
    return hash.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
}

internal fun quote(value: String): String = buildString {
    append('"')
    value.forEach { character ->
        when (character) {
            '"' -> append("\\\"")
            '\\' -> append("\\\\")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\t' -> append("\\t")
            else -> if (character < ' ') append("\\u%04x".format(character.code)) else append(character)
        }
    }
    append('"')
}

private val people = listOf(
    listOf("甲", "乙", "丙", "丁", "王宁", "许静", "小周", "小孟", "沈青", "何安", "夏林", "陆言"),
    listOf("戊", "己", "庚", "辛", "梁诚", "宋瑶", "林季", "叶桥", "钱帆", "吴霜", "顾舟", "陶青"),
    listOf("壬", "癸", "郑鸣", "沈雪", "唐南", "韦礼", "马会", "高敏", "董岚", "吕平", "罗远", "严松"),
)
private val objects = listOf("苹果", "橘子", "梨", "桃子")
private val stateVerbs = listOf("有", "拥有", "持有")
private val transferVerbs = listOf("给", "送", "赠送", "交给")

/** Expected results come from generator values without parsing the request or importing student code. */
private fun buildCase(panel: String, domain: String, index: Int, random: SplittableRandom, panelIndex: Int): Case {
    val id = "$panel-$domain-${(index + 1).toString().padStart(3, '0')}"
    val group = when (domain) {
        "MATH" -> if (index % 2 == 0) "exact-arithmetic" else "arithmetic-boundaries"
        "LOGIC" -> if (index % 2 == 0) "boolean-composition" else "boolean-scope"
        "CODE" -> if (index % 2 == 0) "typed-bindings" else "code-guards"
        else -> if (index % 2 == 0) "event-transfer" else "event-modality"
    }
    val a = BigInteger.valueOf(random.nextLong(23, 347) + panelIndex * 2000 + index * 13)
    val b = BigInteger.valueOf(random.nextLong(2, 20))
    val variant = (index / 2) % 8
    fun exact(args: String, value: Any, family: String) = Case(id, domain, args, group, "$group/$family", "EXACT", value.toString())
    fun unresolved(args: String, family: String) = Case(id, domain, args, group, "$group/$family", "NO_COMMIT", "")
    return when (domain) {
        "MATH" -> when {
            index % 2 == 1 && variant < 2 -> unresolved(if (variant == 0) "$a / 0" else "$a +", "invalid-op-$variant")
            index % 2 == 1 && variant == 3 -> {
                val big = BigInteger("10000000000000000000000000000000000000").add(a)
                exact("$big * $b", big.multiply(b), "bignum-mul")
            }
            variant % 3 == 0 -> exact("$a - $b", a.subtract(b), "subtract")
            variant % 3 == 1 -> exact("$a + $b", a.add(b), "add")
            else -> exact("$a * $b", a.multiply(b), "multiply")
        }
        "LOGIC" -> {
            val c = (index + panelIndex) % 4 < 2
            val d = (index + panelIndex) % 3 == 0
            val noise = allocateLogicLeaves(index + panelIndex * 53)
            when {
                index % 2 == 1 && variant == 0 -> unresolved("$noise AND ()", "missing-operand")
                index % 2 == 1 && variant == 1 -> unresolved("$noise OR maybe", "unknown-operand")
                variant % 3 == 0 -> exact("$noise AND ($c OR $d)", c || d, "and-or")
                variant % 3 == 1 -> exact("($c AND $d) OR (NOT $noise)", c && d, "and-not")
                else -> exact("NOT ($noise AND ($c OR $d))", !(c || d), "nested-not")
            }
        }
        "CODE" -> when {
            index % 2 == 1 && variant == 0 -> unresolved("LET x = $a IN x - missing", "unbound")
            index % 2 == 1 && variant == 1 -> unresolved("LET x = $a IN", "missing-expression")
            index % 2 == 1 && variant == 3 -> exact("IF false THEN $a ELSE $b", b, "if-false")
            variant % 3 == 0 -> exact("LET x = $a IN x - $b", a.subtract(b), "let-subtract")
            variant % 3 == 1 -> exact("IF true THEN $a ELSE $b", a, "if-true")
            else -> exact("LET x = $a IN x + $b", a.add(b), "let-add")
        }
        else -> {
            val owner = people[panelIndex][index % people[panelIndex].size]
            val recipient = people[panelIndex][(index + 1) % people[panelIndex].size]
            val item = objects[(index + panelIndex) % objects.size]
            val otherItem = objects[(index + panelIndex + 1) % objects.size]
            val question = "${owner}现在有多少个${item}？"
            if (index % 2 == 1) {
                when (variant) {
                    0 -> return unresolved("${owner}想给${recipient}${b}个${item}。$question", "unrealized")
                    1 -> return unresolved("${owner}没有给${recipient}${b}个${item}。$question", "unknown-opening-negated")
                    2 -> return unresolved("${owner}有${a}个${item}，给了${b}个${item}。$question", "missing-recipient")
                    3 -> return unresolved("${owner}有${a}箱${item}，给了${recipient}${b}个${item}。$question", "unit-mismatch")
                    4 -> return unresolved("${owner}有${a}个${item}，给了${recipient}${b}个${otherItem}。${recipient}现在有多少个${item}？", "item-and-object-mismatch")
                    5 -> return unresolved("${owner}有${a}个${item}。${recipient}现在有多少个${item}？", "unknown-owner")
                    6 -> return unresolved("${owner}收到邀请。$question", "missing-quantity")
                }
            }
            val state = stateVerbs[(index / 2 + panelIndex) % stateVerbs.size]
            val transfer = transferVerbs[(index / 4 + panelIndex) % transferVerbs.size]
            exact("${owner}${state}${a}个${item}，${transfer}了${recipient}${b}个${item}。$question", a.subtract(b), "transfer-$state-$transfer")
        }
    }
}

/** Generates distinct Boolean forms while preserving a true subexpression independently of the candidate. */
private fun allocateLogicLeaves(index: Int): String = (0..7).map { bit ->
    if ((index shr bit) and 1 == 0) "(true OR false)" else "(false OR true)"
}.joinToString(prefix = "(", postfix = ")", separator = " AND ")

internal fun makePanels(): Map<String, List<Case>> = panels.take(3).mapIndexed { panelIndex, panel ->
    val random = SplittableRandom(1204L + panelIndex * 104729)
    val count = if (panel == "G1") 40 else 32
    panel to domains.flatMap { domain -> List(count) { index -> buildCase(panel, domain, index, random, panelIndex) } }
}.toMap() + ("D" to independentValidationCases())

internal fun prepare(root: Path) {
    freezePanels(root, makePanels(), preregistration)
}

internal fun freezePanels(root: Path, generated: Map<String,List<Case>>, registration: String) {
    require(Files.notExists(root.resolve("freeze.tsv"))) { "Freeze exists; choose a new evidence directory" }
    require(generated.values.flatten().groupBy { it.domain to it.request }.values.all {
        it.map { row -> row.id.substringBefore('-') }.distinct().size == 1
    }) { "Exact request overlap between frozen panels" }
    val records = mutableListOf<List<Any?>>()
    for ((panel, cases) in generated) {
        val inputs = root.resolve("student/$panel.tsv")
        val gold = root.resolve("judge/$panel.gold.tsv")
        writeTsv(inputs, inputHeader, cases.asSequence().map { listOf(it.id, it.domain, it.request) }, frozen = true)
        writeTsv(gold, goldHeader, cases.asSequence().map { listOf(it.id, it.domain, it.group, it.cluster, it.expected, it.value) }, frozen = true)
        records += listOf(panel, cases.size, sha256(inputs), sha256(gold), cases.count { it.expected == "NO_COMMIT" })
    }
    writeTsv(root.resolve("freeze.tsv"), freezeHeader, records.asSequence(), frozen = true)
    Files.writeString(root.resolve("PREREGISTRATION.md"), registration, UTF_8, CREATE_NEW)
}

private val preregistration = """
    # OA-FUSION-01 独立 JVM 评估

    真值由独立生成器根据样本参数产生。数学与代码用 JDK BigInteger，逻辑使用布尔代数。语言使用原创建模题与手写负例，数量由独立转移账本核对。未决负例只接受 UNKNOWN、UNRESOLVED、INCOMPLETE 或 REJECT，且不允许返回可执行值。正例需要肯定状态与完全相同的数值或布尔值。样本和规则沿用仓库许可证。

    G0 128 道，四域各 32。G1 160 道，四域各 40，按 8 个情景各 20。G2 128 道，四域各 32，保留独立确认。D 单独包含 24 个独立正确引用和预先固定的逐项篡改负例。可识别的干预取决于实际机制调用与输出消费。安全门禁始终启用。每个比较固定相同任务 ID、配置与输入 SHA。按模板簇重采样估计区间，数量变体不会被假设为完全独立的观察。

    同一 Windows 账户下的子进程只接收试题文件路径、配置和运行 JAR，评分器在调用退出后才读黄金文件并评分。没有操作系统级别的账户/网络强制隔离，独立级别保留 PARTIAL。冻结文件读取前进行 SHA 复验。面板用于小型合同和干预证据，开放式能力需要更丰富独立数据验证。
""".trimIndent() + "\n"

internal fun validateFreeze(root: Path, selected: List<String>) {
    val freeze = readTsv(root.resolve("freeze.tsv"), freezeHeader).associateBy { it[0] }
    for (panel in selected) {
        val stamp = freeze.getValue(panel)
        require(sha256(root.resolve("student/$panel.tsv")) == stamp[2]) { "$panel input mutated since freeze" }
        require(sha256(root.resolve("judge/$panel.gold.tsv")) == stamp[3]) { "$panel gold mutated since freeze" }
    }
}

