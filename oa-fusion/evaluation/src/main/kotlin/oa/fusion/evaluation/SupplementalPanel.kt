// Codex, 2026-12-04. Independently answer scoped IOC, induction, contextual strategy and paired mode controls.
package oa.fusion.evaluation

import java.nio.file.Path

internal fun prepareSupplement(root: Path) {
    val rows = mutableListOf<Case>()
    fun add(domain: String,prompt: String,family: String,expected: String,value: Any = "") {
        rows += Case("H-${rows.size + 1}",domain,prompt,family,family,expected,value.toString())
    }
    for (variant in 0 until 6) {
        val entity = "coupon-${2 * variant + 13}"
        val decimeters = 3 + variant
        val mass = (130 + 17 * variant) * decimeters
        add("MATH","derive Density($entity) from Mass($entity)=$mass kg;Volume($entity)=$decimeters m3",
            "ioc-density","EXACT","${mass/decimeters} kg/m3")
        add("MATH","derive Density($entity) from Mass($entity)=$mass kg;Volume(other-$variant)=$decimeters m3",
            "ioc-cross-entity","NO_COMMIT")
        add("MATH","derive Density($entity) from Mass($entity)=$mass kg;Volume($entity)=0 m3",
            "ioc-zero-volume","NO_COMMIT")
        val tested = (14L + variant) * (if (variant % 2 == 0) -1 else 1)
        val inputs = listOf(-6L,-3L,0L,11L)
        val constant = variant - 2
        val coefficient = variant % 5 + 2
        fun predictor(x: Long) = when (variant % 3) {
            0 -> coefficient * x + constant
            1 -> coefficient * x*x + constant
            else -> Math.floorMod(x,coefficient.toLong())+constant
        }
        val examples = inputs.joinToString(",") { "$it:${predictor(it)}" }
        for (domain in listOf("MATH","CODE"))
            add(domain,"predict $tested from $examples","program-${variant % 3}","EXACT",predictor(tested))
        add("MATH","predict $tested from 0:0","program-ambiguous","NO_COMMIT")
        add("CODE","predict 11 from $examples","program-probe-leak","REJECT_INPUT")
        val probe = (variant * 5 + 7) % 16
        for (scope in 0..2) {
            fun bit(value: Int, position: Int) = (value and (1 shl position)) != 0
            fun truth(value: Int) = when (scope) {
                0 -> bit(value,variant % 4) && bit(value,(variant+1) % 4)
                1 -> bit(value,variant % 4) xor bit(value,(variant+1) % 4) xor bit(value,(variant+2) % 4)
                else -> if (bit(value,variant % 4)) bit(value,(variant+1) % 4) else bit(value,(variant+2) % 4)
            }
            val observations = (0..15).filter { it != probe }.joinToString(",") { "$it:${truth(it)}" }
            add("LOGIC","synthesize bit($probe) from $observations","strategy-$scope","EXACT",truth(probe))
        }
        val owner = listOf("傅菱","欧阳慧","洪羽","夏南","侯静","冯华")[variant]
        val other = listOf("安明","宋溪","牛昊","史颖","郭静","费方")[variant]
        val n = 31 + variant
        val delta = 5 + variant
        val overt = listOf(owner,"有",n.toString(),"个","桃子","。",owner,"给","了",other,delta.toString(),"个","桃子","。",owner,"现在","有","多少","个","桃子","？")
        val elided = listOf(owner,"有",n.toString(),"个","桃子","，","给","了",other,delta.toString(),"个","桃子","。",owner,"现在","有","多少","个","桃子","？")
        for ((slot,words) in listOf("overt" to overt,"elided" to elided)) {
            val sentence = words.joinToString("")
            add("SEMANTIC","CONTEXTUAL::$sentence","mode-$slot-contextual","EXACT",n-delta)
            if (slot == "elided") add("SEMANTIC","STRICT::$sentence","mode-$slot-strict","NO_COMMIT")
            else add("SEMANTIC","STRICT::$sentence","mode-$slot-strict","EXACT",n-delta)
            add("SEMANTIC","TEACHER::"+words.joinToString("|"),"mode-$slot-teacher","EXACT",n-delta)
        }
    }
    require(rows.distinctBy { it.domain to it.request }.size == rows.size)
    freezePanels(root,mapOf("H" to rows),"""
        # OA-FUSION-01R 补充机制和边界面板

        H 针对普通入口的有证据 IOC 密度、跨对象和零除拒答、有限数值归纳的外部探针、歧义及泄漏控制。
        位合成测试采用三组独立真值函数，同一外部探针答案从学生可用观察中删除。固定二元策略对照由受测进程执行。
        同一中文题面在自主上下文、严格模式和独立教师词界下配对。教师条件只附加词界，借此区分词界帮助与不同题目难度。
        本面板与早期封存内容分开。无完整工程师外部评审，位合成与归纳结果只适用于已列有限输入域。
    """.trimIndent()+"\n")
}
