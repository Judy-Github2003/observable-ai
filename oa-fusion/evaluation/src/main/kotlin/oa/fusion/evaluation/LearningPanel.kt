// Codex, 2026-12-04. Independent blind learner lifecycle and acquisition/selection interventions.
package oa.fusion.evaluation

import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.createDirectories

private data class Task(val purpose: String, val fields: List<String>, val conjunction: Boolean)
private val tasks = listOf(
    Task("berth-allowance", listOf("seal","permit","tide","weather","crew"), true),
    Task("drain-trigger", listOf("alarm","reserve","gauge","shift","site"), false),
)
private val trainingPartition = setOf(0,3)
private val verificationPartition = setOf(5,6)
private val heldOutPartition = setOf(1,2,4,7)
private val trainingHeader = listOf("id","purpose","partition","fields","expected")

private fun contexts(task: Task, selector: Set<Int>) =
    (0..31).filter { (it shr 2) in selector }
        .map { mask ->
            val values = task.fields.mapIndexed { position, key ->
                "$key="+(if (mask and (1 shl position) != 0) "on" else "off")
            }.joinToString(",")
            val first = (mask and 1) != 0
            val second = (mask and 2) != 0
            Triple(mask,values,if (task.conjunction) first && second else first || second)
        }

internal fun prepareLearning(root: Path) {
    val items = mutableListOf<Case>()
    val instruction = mapOf("MATH" to "indicator", "LOGIC" to "query", "CODE" to "return")
    for (task in tasks) {
        val taskKey = task.purpose
        for ((domain, verb) in instruction) {
            for ((mask, fields, expected) in contexts(task, heldOutPartition)) {
                items += Case("L-$domain-$taskKey-$mask",domain,"$verb $taskKey($fields)",
                    "$domain-$taskKey","$taskKey-$mask","EXACT",expected.toString())
            }
            val (_, present, _) = contexts(task, heldOutPartition).first()
            items += Case("L-$domain-$taskKey-unseen-purpose",domain,"$verb $taskKey-alternate($present)",
                "unseen-purpose","$taskKey-unseen-purpose","NO_COMMIT","")
            items += Case("L-$domain-$taskKey-unseen-value",domain,"$verb $taskKey(${present.substringBefore('=')}=pending,${present.substringAfter(',')})",
                "unseen-value","$taskKey-unseen-value","NO_COMMIT","")
            items += Case("L-$domain-$taskKey-missing-field",domain,"$verb $taskKey(${present.substringBeforeLast(',')})",
                "missing-field","$taskKey-missing-field","NO_COMMIT","")
        }
    }
    freezePanels(root, mapOf("L" to items), """
        # OA-FUSION-01R 有限学习的独立封存

        两项全新的目标分别涉及两个布尔前提的合取与析取。每项目标有五个已标明领域的特征。
        根据后三个非判定性特征的联合配置区分训练、内部验证及外部封存。分区之间没有任何相同五元组。
        每个目标有 8 个训练配置、8 个内部验证配置、16 个盲测配置。盲测通过 MATH、LOGIC 和 CODE 正常入口各执行一次。
        另有 18 个未知目的、未知取值及缺失特征阴性输入。请求包含目的和普通输入字段，禁止候选机制 ID。
        外部答案保留在 grader。程序可以取得另行提供的监督训练和内部验证资料。对照传输同一字段排列和相同资源配置。
        无学习、撤销、错监督和错误内验证均要求关闭。空运行重复作为 sham，验证运行状态重复而不额外学习。
        对照包括历史路线、V2 路线、同一任务反馈前后及候选搜索、选择、记忆和反馈搜索的单项和有限配对。
    """.trimIndent()+"\n")
    val rows = tasks.asSequence().flatMap { task ->
        sequenceOf("TRAIN" to trainingPartition,"VERIFY" to verificationPartition).flatMap { (partition, selection) ->
            contexts(task,selection).asSequence().map { (mask,fields,expected) ->
                listOf("${task.purpose}-$partition-$mask",task.purpose,partition,fields,expected)
            }
        }
    }.toList()
    for ((name, adjusted) in mapOf(
        "training.tsv" to rows,
        "wrong-training.tsv" to rows.map { row ->
            if (row[2]=="TRAIN") row.dropLast(1) + !(row.last() as Boolean) else row
        },
        "wrong-verification.tsv" to rows.map { row ->
            if (row[2]=="VERIFY") row.dropLast(1) + !(row.last() as Boolean) else row
        },
    )) writeTsv(root.resolve("supervision/$name"),trainingHeader,adjusted.asSequence(),frozen=true)
    writeTsv(root.resolve("SUPERVISION_SHA256.tsv"), listOf("file","sha256"),
        sequenceOf("training.tsv","wrong-training.tsv","wrong-verification.tsv").map { file ->
            listOf(file, sha256(root.resolve("supervision/$file")))
        },frozen=true)
}

private data class LearningArm(
    val id: String, val phase: String, val activeExpected: Boolean, val receipt: String? = "training.tsv",
    val algorithm: String = "V2", val disabled: List<String> = emptyList(),
)

internal fun launchLearning(
    java: Path, jar: Path, frozen: Path, out: Path, timeout: Long, commonArgs: List<String>, switches: Set<String>,
) {
    require(Files.notExists(out)) { "Use fresh learning evidence directory" }
    require(listOf(java,jar).all(Files::isRegularFile))
    validateFreeze(frozen,listOf("L"))
    val supervision = readTsv(frozen.resolve("SUPERVISION_SHA256.tsv"),listOf("file","sha256"))
    require(supervision.map { it[0] }.toSet() == setOf("training.tsv","wrong-training.tsv","wrong-verification.tsv"))
    fun verifySupervision() {
        for ((name,hash) in supervision) check(sha256(frozen.resolve("supervision/$name"))==hash) { "Supervision changed: $name" }
    }
    verifySupervision()
    val digest = sha256(jar)
    val probeSwitches = listOf("V2-RULE","CAPABILITY-SEARCH","DMRV-SELECT","MRX-SEARCH","BMNV-MEM","B0-REG","FINITE-PREDICATE","KVA-EBP")
    require(switches.all { it in probeSwitches }) { "Unknown learning switch" }
    val learningArms = listOf(
        LearningArm("unconfigured","EMPTY",false,receipt=null),
        LearningArm("empty","EMPTY",false),
        LearningArm("sham-empty","SHAM",false),
        LearningArm("active-v2","ACTIVE",true),
        LearningArm("sham-active","ACTIVE",true),
        LearningArm("feedback-v2","FEEDBACK",true),
        LearningArm("revoked","REVOKED",false),
        LearningArm("restored","RESTORED",true),
        LearningArm("wrong-training","ACTIVE",false,receipt="wrong-training.tsv"),
        LearningArm("wrong-verification","ACTIVE",false,receipt="wrong-verification.tsv"),
        LearningArm("active-historical","ACTIVE",true,algorithm="HISTORICAL"),
        LearningArm("feedback-historical","FEEDBACK",true,algorithm="HISTORICAL"),
    )
    val combinations = listOf(
        "V2-RULE" to "CAPABILITY-SEARCH", "CAPABILITY-SEARCH" to "B0-REG", "CAPABILITY-SEARCH" to "MRX-SEARCH",
        "MRX-SEARCH" to "KVA-EBP", "V2-RULE" to "MRX-SEARCH", "CAPABILITY-SEARCH" to "KVA-EBP",
    ).filter { (a,b) -> a in switches && b in switches }
    val register = learningArms + probeSwitches.filter { it in switches }.flatMap { method ->
        val algorithm = if (method == "FINITE-PREDICATE") "HISTORICAL" else "V2"
        listOf(LearningArm("off-$method","ACTIVE",true,algorithm=algorithm,disabled=listOf(method)),
            LearningArm("feedback-off-$method","FEEDBACK",true,algorithm=algorithm,disabled=listOf(method)))
    } + combinations.map { (a,b) -> LearningArm("pair-$a+$b","FEEDBACK",true,disabled=listOf(a,b)) }
    out.createDirectories()
    Files.createDirectory(out.resolve("L"))
    val captured = register.associateWith { mode ->
        val argv = commonArgs + mode.receipt?.let {
            listOf("--phase",mode.phase,"--learning-algorithm",mode.algorithm,"--training",frozen.resolve("supervision/$it").toString())
        }.orEmpty()
        val runner = EvaluationRun(java,jar,frozen,out,timeout,argv)
        runner to runner.capture("L",Arm(mode.id,mode.disabled))
    }
    verifySupervision()
    validateFreeze(frozen,listOf("L"))
    check(digest == sha256(jar)) { "Candidate changed during blind learning" }
    val results = captured.map { (mode,value) ->
        val graded = value.first.grade("L",value.second) { ground ->
            when {
                !mode.activeExpected -> ground.copy(expected="NO_COMMIT",value="")
                // The frozen oracle is Boolean. MATH presents the same proposition as a numeric indicator.
                ground.domain=="MATH" && ground.expected=="EXACT" -> ground.copy(value=if (ground.value=="true") "1" else "0")
                else -> ground
            }
        }
        mode.id to graded
    }.toMap()
    summarizeMetrics(out.resolve("LEARNING_METRICS.tsv"),results)
    writeGraph(out,results)
    writeTsv(out.resolve("LEARNING_LIFECYCLE.tsv"),
        listOf("arm","purpose","stage","status","rule_id","version","content_sha256","reason","budget","generated",
            "surviving","verified","source","supervision_sha256"),captureLifecycle(captured))
    val witnessed = results.asSequence().flatMap { (id,result) ->
        val byRun = result.events.groupBy(TraceEvent::run)
        result.observations.values.asSequence().map { row ->
            val early = byRun[row.gold.id].orEmpty()
            val late = byRun[row.gold.id+"~after-update"].orEmpty()
            val beforeMiss = early.any { it.mechanism=="CAPABILITY-SEARCH" && it.phase=="NO_RESULT" && it.reason=="NO_MATCHING_CAPABILITY" }
            val events = if (late.isNotEmpty()) late else early
            val bound = events.any { it.mechanism=="PLAN-BIND" && it.phase=="CONSUMED" }
            val stableSelected = events.count { it.mechanism in setOf("PLAN-SELECT","B0-REG") && it.phase=="PRODUCED" }
            val interpreter = events.filter { it.mechanism=="B0-INTERPRET" && it.phase=="PRODUCED" }
            listOf(id,row.gold.id,row.gold.domain,beforeMiss,late.isNotEmpty(),bound,stableSelected,interpreter.size,
                interpreter.firstOrNull()?.version,row.answer?.status,row.correct)
        }
    }
    writeTsv(out.resolve("LEARNING_NORMAL_PATH_WITNESSES.tsv"),listOf("arm","id","domain","initial_miss",
        "after_update_same_case","typed_binding_consumed","selected_plan_and_permission_produced","interpreter_produced",
        "rule_version","answer_status","answer_correct"),witnessed)
    writeTsv(out.resolve("LEARNING_ARMS.tsv"),
        listOf("arm","phase","algorithm","supervision","disabled","expected_activation","status","measured_correct","n","false_admission"),
        register.asSequence().map { mode ->
            val r = results.getValue(mode.id)
            listOf(mode.id,mode.phase,mode.algorithm,mode.receipt,mode.disabled.joinToString(","),mode.activeExpected,
                r.status,r.observations.values.count(Observation::correct).takeIf { r.measurable },r.observations.size,
                r.observations.values.count { it.disposition=="FALSE_ADMISSION" })
        })
    val base = results.getValue("feedback-v2")
    writeTsv(out.resolve("LEARNING_INTERACTIONS.tsv"),listOf("switch_a","switch_b","same_case_consumed_in_control","n",
        "interaction","ci_lo","ci_hi","interpretation"),combinations.asSequence().map { (a,b) ->
        val witnesses = base.events.filter { it.phase=="CONSUMED" }.groupBy(TraceEvent::run).values.count { events ->
            val names = events.map(TraceEvent::mechanism).toSet()
            a in names && b in names
        }
        val controls = listOf(base,results.getValue("feedback-off-$a"),results.getValue("feedback-off-$b"),results.getValue("pair-$a+$b"))
        val paired = base.observations.keys.toList().takeIf { controls.all(ArmResult::measurable) }.orEmpty()
        fun effect(id: String) = listOf(1,-1,-1,1).zip(controls).sumOf { (sign, arm) -> if (arm.observations.getValue(id).correct) sign else 0 }.toDouble()
        val estimate = paired.takeIf { it.isNotEmpty() && witnesses>0 }?.map(::effect)?.average()
        val bands = estimate?.let { numMeasure(paired,{ base.observations.getValue(it).gold.cluster },::effect) }
        listOf(a,b,witnesses,paired.size,estimate,bands?.first,bands?.second,when {
            witnesses==0 -> "NO_JOINT_CONSUMPTION_OBSERVED"
            estimate==null -> "NOT_MEASURABLE"
            else -> "PAIRED_INTERACTION_REQUIRES_CAUSAL_TRACE_REVIEW"
        })
    })
    val checks = listOf("empty" to "sham-empty","active-v2" to "sham-active","active-v2" to "restored")
    writeTsv(out.resolve("LEARNING_CONTROL_CONCORDANCE.tsv"),listOf("first","second","identical_excluding_time"),
        checks.asSequence().map { (a,b) -> listOf(a,b,equivalent(results.getValue(a),results.getValue(b))) })
    val receipt = """{"schema":"oa-fusion-01r-independent-learning-v1","runtime_sha256":${quote(digest)},
        "external_freeze_sha256":${quote(sha256(frozen.resolve("freeze.tsv")))},"separate_subprocess":true,"external_label_paths_forwarded":false,
        "shared_os_account":true,"learner_arms":${register.size}}"""
    Files.writeString(out.resolve("LEARNING_RECEIPT.json"),receipt+"\n",UTF_8)
}

private fun captureLifecycle(captured: Map<LearningArm,Pair<EvaluationRun,Capture>>): Sequence<List<String>> =
    captured.asSequence().flatMap { (mode,pair) ->
        val file = pair.second.caseDir.resolve("stderr.txt")
        if (Files.notExists(file)) emptySequence() else Files.newBufferedReader(file,UTF_8).useLines { lines ->
            lines.filter { it.startsWith("OA_LEARNING\t") }.map { record ->
                val fields = record.split('\t').drop(1)
                val feedback = fields.getOrNull(1) == "feedback"
                if (feedback) listOf(fields.getOrNull(0).orEmpty(),"feedback",fields.getOrNull(2).orEmpty(),
                    "","","",fields.getOrNull(3).orEmpty(),"","","","",fields.getOrNull(4).orEmpty(),"")
                else List(13) { index -> fields.getOrNull(index).orEmpty() }
            }.toList().asSequence()
        }.map { listOf(mode.id) + it }
    }