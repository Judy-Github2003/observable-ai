// Codex, 2026-12-04. Novel 01R exam families authored independently of runtime and the previous sealed gold.
package oa.fusion.evaluation

import java.math.BigDecimal
import java.math.BigInteger
import java.nio.file.Path
import java.util.SplittableRandom

private data class Novel(val input: String, val expectation: String, val answer: String = "")
private fun exactly(input: String, answer: Any) = Novel(input, "EXACT", answer.toString())
private fun unknown(input: String) = Novel(input, "UNKNOWN_RESULT")
private fun rejected(input: String) = Novel(input, "REJECT_INPUT")
private fun abstain(input: String) = Novel(input, "NO_COMMIT")
private fun bounded(input: String) = Novel(input, "RESOURCE_BOUND")
private fun BigDecimal.canonical() = stripTrailingZeros().toPlainString()

internal fun prepareNovel(root: Path) {
    freezePanels(root, novelPanels.associateWith { panel ->
        when (panel) {
            "ND" -> freshValidationCases()
            else -> buildNovelPanel(panel, if (panel == "N0") 24 else 64)
        }
    }, novelRegistration)
}

private fun buildNovelPanel(panel: String, size: Int): List<Case> {
    val index = novelPanels.indexOf(panel)
    val random = SplittableRandom(64124973L + index * 104729L)
    return domains.flatMap { domain -> List(size) { local ->
        val family = local % 16
        val variant = local / 16
        // Disjoint value ranges and semantic persons make workload and lexical differences visible by panel.
        val a = 50L + index * 503L + family * 11L + variant * 17L + random.nextLong(1,9)
        val b = 3L + random.nextLong(2,20)
        val c = 2L + variant
        val sample = when (domain) {
            "MATH" -> mathCase(family,a,b,c)
            "LOGIC" -> logicCase(family,a,b,c)
            "CODE" -> codeCase(family,a,b,c)
            else -> languageCase(family,index,variant,a,b,c)
        }
        val condition = if (sample.input.startsWith("TEACHER::")) "teacher" else if (sample.input.startsWith("STRICT::")) "strict" else "autonomous"
        val prefix = "$domain-$condition"
        val id = "$panel-$domain-${(local+1).toString().padStart(3,'0')}"
        Case(id,domain,sample.input,prefix,"$prefix-$family",sample.expectation,sample.answer)
    } }
}

private fun mathCase(family: Int, a: Long, b: Long, c: Long): Novel = when (family) {
    0 -> exactly("-$a + $b", b-a)
    1 -> exactly("$a - -$b",a+b)
    2 -> exactly("$a.25 * $b",BigDecimal("$a.25").multiply(BigDecimal(b)).canonical())
    3 -> exactly("${(a*b)} / $b",a)
    4 -> exactly("$a.125 + $b.875",a+b+1)
    5 -> exactly("$a.26 - $b.61",BigDecimal("$a.26").subtract(BigDecimal("$b.61")).canonical())
    6 -> exactly("$a.000 == $a",true)
    7 -> exactly("${a+c} == $a",false)
    8 -> exactly("$a.1 / 2",BigDecimal("$a.1").divide(BigDecimal.valueOf(2)).canonical())
    9 -> {
        val left=BigInteger("1000000000000000000000000000000000000000000000000").add(BigInteger.valueOf(a))
        val right=BigInteger("100000000000000000000000000000000000000").add(BigInteger.valueOf(b))
        exactly("$left * $right",left.multiply(right))
    }
    10 -> abstain("$a / 0")
    11 -> rejected("$a + unit")
    12 -> rejected("NaN_$a - $b")
    13 -> abstain("$a kg + $b s")
    14 -> bounded("${a.toString().repeat(180)} + $b")
    else -> exactly("0 * -$a",0)
}

private fun logicCase(family: Int, a: Long, b: Long, c: Long): Novel {
    val first = (a % 2 == 0L)
    val second = (b % 2 == 0L)
    val clause = "($a == ${a + c})"
    return when (family) {
        0 -> exactly("unknown AND ($clause AND $first)",false)
        1 -> exactly("unknown OR (NOT $clause OR $first)",true)
        2 -> unknown("unknown AND (NOT $clause OR $first)")
        3 -> unknown("unknown OR ($clause AND $second)")
        4 -> unknown("IF unknown THEN $clause ELSE (NOT $clause)")
        5 -> exactly("IF (NOT $clause) THEN $first ELSE $second",first)
        6 -> exactly("LET a = ($a == $a.00) IN a AND $first",first)
        7 -> exactly("LET a = ($a == $b) IN a OR $second",a == b || second)
        8 -> exactly("NOT (($a + $b) == ${a+b+c})",true)
        9 -> exactly("($a >= $b) AND ($b >= $a)",a == b)
        10 -> rejected("LET a = $a IN a")
        11 -> rejected("$first AND ($a + $b)")
        12 -> rejected("$first OR )$a")
        13 -> bounded("${"NOT ".repeat(90)}($a == $a)")
        14 -> exactly("($first OR $second) AND (NOT $second OR $clause)",(first||second)&&!second)
        else -> unknown("(($a + $b) == ${a+b}) AND unknown")
    }
}

private fun codeCase(family: Int, a: Long, b: Long, c: Long): Novel = when (family) {
    0 -> exactly("LET x = $a IN LET x = x + $b IN x * $c",(a+b)*c)
    1 -> exactly("LET x = $a IN IF (x == $a) THEN (x - $b) ELSE $c",a-b)
    2 -> exactly("IF ($a == $a) THEN ($a + $b * $c) ELSE (1 / 0)",a+b*c)
    3 -> exactly("LET x = $a.5 IN LET y = $b.25 IN (x - y) + $c",BigDecimal("$a.5").subtract(BigDecimal("$b.25")).add(BigDecimal(c)).canonical())
    4 -> exactly("LET x = $a IN LET y = x + $b IN (y - $c) * x",(a+b-c)*a)
    5 -> exactly("LET result = ($a == ${a+b}) IN IF result THEN $b ELSE $c",c)
    6 -> exactly("LET a = true IN LET a = (NOT a) IN IF a THEN $a ELSE $b",b)
    7 -> unknown("LET x = unknown IN IF x THEN $a ELSE $b")
    8 -> rejected("LET x = $a IN x + true")
    9 -> rejected("IF ($a == $b) THEN $b ELSE false")
    10 -> rejected("LET x = $a IN y - x")
    11 -> rejected("LET x = $a IN LET y = x IN")
    12 -> exactly("IF ($a == $a.000) THEN ((-$b) * $c) ELSE $a",-b*c)
    13 -> bounded("LET x = $a IN ${"(".repeat(90)}x${")".repeat(90)}")
    14 -> abstain("LET x = $a IN x / (x - $a)")
    else -> exactly("LET push = $a IN LET pull = $b IN IF (push == pull) THEN $c ELSE (push + pull)",if (a == b) c else a+b)
}

private val persons = listOf(
    listOf("秦雪","张莹","江澜","杜宁","穆方","石庆","阿岑","龚安"),
    listOf("顾莹","唐嘉","穆冬","余见","柳页","闻川","卢晖","章岩"),
    listOf("石清","魏姗","孙旻","汤浩","平瑜","周泽","易星","林锋"),
)
private val items = listOf("梨","橘子","苹果","桃子")
private val classLabels = listOf("水果","日用品","器具","文具")
private val classSubjects = listOf(
    listOf("菠萝","牙刷","石磨","铅笔"),
    listOf("芒果","毛巾","杠杆","钢笔"),
    listOf("枇杷","手帕","剪刀","直尺"),
)

private fun languageCase(family: Int, index: Int, variant: Int, a: Long,b: Long,c: Long): Novel {
    val names = persons[index]
    val owner = names[(variant+family)%names.size]
    val other = names[(variant+family+1)%names.size]
    val third = names[(variant+family+2)%names.size]
    val item = items[variant]
    val otherItem = items[(variant + 1) % items.size]
    val place = listOf(listOf("教室","门厅","阅览室","仓库"),listOf("礼堂","走廊","资料室","庭院"),listOf("书房","楼道","办公室","展厅"))[index][variant]
    val attribute = listOf("安静","坚硬","整齐","清晰")[variant]
    val question = "${owner}现在有多少个${item}？"
    val possession = "${owner}有${a}个${item}"
    return when (family) {
        0 -> exactly("STRICT::$possession。$question", a)
        1 -> exactly("$possession。${owner}给了${other}${b}个${item}。${owner}交给了${third}${c}个${item}。$question",a-b-c)
        2 -> exactly("$possession。${other}有${b}个${item}。${other}送给${owner}${c}个${item}。$question",a+c)
        3 -> exactly("${other}有${b}个${item}。$possession。${owner}送给${other}${c}个${item}。${other}现在有多少个${item}？",b+c)
        4 -> exactly("$possession。${owner}有${b}个${otherItem}。${owner}给了${other}${c}个${item}。$question",a-c)
        5 -> exactly("$possession。${owner}把${b}个${item}送给了${other}。$question",a-b)
        6 -> exactly("TEACHER::$owner|有|$a|个|$item|。|$owner|给|了|$other|$b|个|$item|。|$owner|现在|有|多少|个|$item|？",a-b)
        7 -> {
            val subject=classSubjects[index][variant]
            val target=classLabels[variant]
            exactly("${subject}是一种${target}。","CLASSIFICATION:$subject:$target")
        }
        8 -> exactly("${owner}在${place}。","LOCATION:$owner:$place")
        9 -> exactly("${place}很${attribute}。","ATTRIBUTE:$place:$attribute")
        10 -> abstain("STRICT::$possession，给了${other}${b}个${item}。$question")
        11 -> exactly("CONTEXTUAL::$possession，给了${other}${b}个${item}。$question",a-b)
        12 -> abstain("$possession。${owner}给了${other}${b}个${item}。${other}现在有多少个${item}？")
        13 -> exactly("$possession。${owner}没给${other}${b}个${item}。$question",a)
        14 -> abstain("${owner}有${a}箱${item}。${owner}给了${other}${b}个${item}。$question")
        else -> abstain("如果${third}给${owner}${a}个${item}，${owner}想交给${other}${b}个。$question")
    }
}

private val novelRegistration = """
    # OA-FUSION-01R 新独立封存范围

    N0 每域 24 个开发/探索输入。N1 和 N2 各含每域 64 个输入，后者供独立确认。
    每域预定义 16 个题族，参数随机流固定，标签由独立精确整数/小数运算、有限真值推导、人工角色和事件账本给出。
    N0/N1/N2 的题面无精确重叠。N1 和 N2 仍共享题族概念，结果适用于所列合同，不做自由语言或开放域泛化。
    相同对象和单位的已有数量可以做证据约束的事件演算。受让人未知既有存量时不假设为零。否定只排除其作用域的动作。
    STRICT 对省略的必要角色接受拒绝或未决。CONTEXTUAL 的单一明示先行词可以合法照应。TEACHER 提供词界，按独立分层统计；未经提供词界的题面按自主条件处理。
    对数字、布尔值及显式分类/位置/属性，期望核对完整返回值。未知、拒绝、预算和宽泛安全不提交按独立标签区分。
    ND 使用独立的直接引用布局和逐项篡改，语料与 01 不同，参考内容不由学生构造。
    没有候选、期望或评分在预测之前传给学生进程，学生只读题面、合法资产和正式控制配置。同一运行账户的访问权限限制另列。
    通过 N0 冻结观测和 N1 未评分实跑的真实边确定 N2 预注册候选交互的可测性。冻结题目、Oracle 和候选后不得使用 N1/N2 结果调参。
""".trimIndent()+"\n"

