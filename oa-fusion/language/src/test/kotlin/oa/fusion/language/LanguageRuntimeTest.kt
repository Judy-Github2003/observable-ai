// Codex, 2026-12-04. Exercise independent injection and 01R language behavior through the public entry point.
package oa.fusion.language

import java.math.BigInteger
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class LanguageRuntimeTest {
    private val text = "甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？"

    @Test fun explicitMandarinProjectsOperands() {
        val events = mutableListOf<LanguageStep>()
        val engine = LanguageRuntime()
        val result = engine.analyze(text,observe=events::add)
        assertEquals(LanguageStatus.ACCEPT,result.status,result.reason)
        assertEquals(listOf(StructureKind.POSSESSION,StructureKind.TRANSFER,StructureKind.QUANTITY_QUERY),result.events.map { it.kind })
        val goal = assertNotNull(result.goal)
        assertEquals(BigInteger.valueOf(5),goal.initial)
        assertEquals(BigInteger.valueOf(2),goal.debit)
        assertEquals("甲",result.events[1].actor)
        assertEquals("乙",result.events[1].recipient)
        val participating = setOf("STCN-SEG","GSC-CHART","GSC-VALID","SL2-EVENT","L2G-BRIDGE")
        assertTrue(events.filter { it.disposition != "REJECTED" }.map { it.mechanism }.containsAll(participating))
        assertEquals(result,engine.analyze(text))
        assertNull(engine.analyze(text,setOf("GSC-RULE:gsc-vp-obj")).goal)
        assertNull(engine.analyze(text,setOf("L2G-BRIDGE")).goal)
        assertEquals(result,engine.analyze(text))
    }

    @Test fun unsafeCommitmentStaysUnresolved() {
        val cases = listOf(
            "甲有5个苹果，甲想给乙2个苹果。甲现在有多少个苹果？",
            "甲有5个苹果，甲没给乙2个苹果。甲现在有多少个苹果？",
            "如果甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？",
            "甲有5个苹果，给了乙2盒苹果。甲现在有多少个苹果？",
            "甲有5个苹果，给了乙9个苹果。甲现在有多少个苹果？",
            "甲有5个苹果，给了2个苹果。甲现在有多少个苹果？",
            "甲有5个苹果。给了乙2个苹果。甲现在有多少个苹果？",
            "甲有5个苹果，给乙2个苹果。甲现在有多少个苹果？",
            "甲有5个苹果，给了乙2个苹果。乙现在有多少个苹果？",
        )
        val runtime = LanguageRuntime()
        for (input in cases) {
            val actual = runtime.analyze(input)
            assertNull(actual.goal,input)
            assertNull(actual.quantityPlan,input)
            assertTrue(actual.tokens.isNotEmpty(),input)
        }
    }

    @Test fun directManualReferenceAndMutations() {
        val source = "甲给了乙2个苹果"
        fun slot(role: String,start: Int,stop: Int) = Slot(role,source.substring(start,stop),TextSpan(start,stop,start,stop))
        val candidate = StructureCandidate(StructureKind.TRANSFER,TextSpan(0,8,0,8),slot("predicate",1,2),
            listOf(slot("actor",0,1),slot("recipient",3,4),slot("quantity",4,5),slot("unit",5,6),slot("item",6,8)),Scope.ASSERTED)
        val validator = LanguageRuntime()
        assertTrue(validator.validate(source,candidate).accepted)
        assertFalse(validator.validate(source,candidate.copy(slots=candidate.slots.filter { it.role != "recipient" })).accepted)
        assertFalse(validator.validate(source,candidate.copy(scope=Scope.NEGATED)).accepted)
        assertFalse(validator.validate(source,candidate.copy(ruleIds=listOf("forged"))).accepted)
        val swapped = candidate.slots.map {
            when (it.role) { "actor" -> it.copy(role="recipient"); "recipient" -> it.copy(role="actor"); else -> it }
        }
        assertFalse(validator.validate(source,candidate.copy(slots=swapped)).accepted)
        val shifted = candidate.slots.map { if (it.role == "quantity") it.copy(text="3") else it }
        assertFalse(validator.validate(source,candidate.copy(slots=shifted)).accepted)
    }

    @Test fun unicodeCoordinatesAndLexicalPosWithoutSyntax() {
        val lexicon = LexicalPort { form -> if (form == "苹果")
            listOf(LexicalEntry(form,"NOUN","fixture","1","sense-a",3))
            else emptyList() }
        val input = "🙂 苹果"
        val result = LanguageRuntime(lexicon).analyze(input)
        assertNull(result.goal)
        val word = result.tokens.last()
        assertEquals("苹果",word.text)
        assertEquals("NOUN",word.pos)
        assertEquals("sense-a",word.classUses.single().stableSense)
        assertEquals(TextSpan(2,4,3,5),word.span)
    }

    @Test fun frozenValencyRunsAfterCandidateAndKeepsUnknown() {
        val words = mapOf("购买" to "VERB", "睡觉" to "VERB", "研测" to "VERB")
        val runtime = LanguageRuntime(LexicalPort { form -> words[form]?.let { listOf(LexicalEntry(form,it,"fixture","1")) }.orEmpty() })
        val incomplete = runtime.analyze("甲购买了")
        val matches = incomplete.valencies.values.filter { it.predicate == "购买" }
        assertTrue(matches.any { it.status == PermitStatus.MISSING_REQUIRED_SLOT && it.missing == setOf("object") },incomplete.toString())
        val removed = runtime.analyze("甲购买了",setOf("SSE-VAL"))
        assertEquals(incomplete.candidates,removed.candidates)
        assertTrue(removed.valencies.isEmpty())
        assertNull(runtime.analyze(text,setOf("SSE-VAL")).goal)
        assertTrue(runtime.analyze("甲睡觉了").valencies.values.any { it.status == PermitStatus.LICENSED_MATCH })
        assertTrue(runtime.analyze("甲研测了").valencies.values.any { it.status == PermitStatus.UNLICENSED_PREDICATE && !it.blocks })
    }

    @Test fun hypotheticalSessionCanBeIndependentlyDisabled() {
        val runtime = LanguageRuntime()
        val linked = runtime.analyze(text)
        assertNotNull(linked.goal)
        val calls = mutableListOf<LanguageStep>()
        runtime.analyze(text,observe=calls::add)
        val selectedProjection = calls.single { it.mechanism == "L2G-BRIDGE" && it.disposition == "PRODUCED" }
        val eventReads = calls.filter { it.mechanism == "SL2-STATE" && it.reason == "LOCAL_UNIQUE_OVERT_ACTOR" }
        assertTrue(eventReads.size > 1) // All competing token paths execute their own request-local state.
        assertTrue(eventReads.all { read -> calls.any { it.mechanism == "SL2-EVENT" && read.output in it.inputs } })
        assertEquals(linked.projectionOccurrence,selectedProjection.output)
        val disabled = runtime.analyze(text,setOf("SL2-STATE"))
        assertNull(disabled.goal)
        assertNull(disabled.events.first { it.kind == StructureKind.TRANSFER }.actor)
        assertNotNull(runtime.analyze(text.replace("，给了","，甲给了"),setOf("SL2-STATE")).goal)
        assertEquals(linked,runtime.analyze(text))
    }

    @Test fun frozenSegmentationPathsAgreeAndDecimalChangeIsExplicit() {
        val lexicon = LexicalPort { form -> if (form == "苹果")
            listOf(LexicalEntry(form,"NOUN","fixture","1",frequency=3)) else emptyList() }
        val engine = LanguageRuntime(lexicon)
        val parity = mapOf(
            "🙂 苹果" to listOf("🙂","苹果"),
            "苹果，苹果" to listOf("苹果","，","苹果"),
            "冰箱 书" to listOf("冰","箱","书"),
            "火车站：乙" to listOf("火","车","站","：","乙"),
            "甲苹果" to listOf("甲","苹果"),
        )
        for ((input,expected) in parity) assertEquals(expected,engine.analyze(input).tokens.map { it.text },input)
        // The frozen fixture lacked a numeric sense for 123.5. The new lexical shape emits one decimal arc.
        assertEquals(listOf("123.5","苹果"),engine.analyze("123.5 苹果").tokens.map { it.text })
    }

    @Test fun exactBoundedNumbers() {
        assertEquals(BigInteger("98200102"),Numbers.parse("九千八百二十万零一百零二"))
        assertEquals(BigInteger("123456789000001"),Numbers.parse("１２３４５６７８９０００００１"))
        assertNull(Numbers.parse("几百"))
        assertNull(Numbers.parse("十十"))
    }
    @Test fun orderedMovementAndIndependentHoldingsStayTyped() {
        val runtime = LanguageRuntime()
        val input = "丁有9支铅笔，辛有4支铅笔。丁给了辛3支铅笔，辛给了庚2支铅笔。辛还有多少支铅笔？"
        val result = runtime.analyze(input,mode=LanguageMode.STRICT)
        assertEquals(LanguageStatus.ACCEPT,result.status,result.reason)
        val plan = assertNotNull(result.quantityPlan)
        assertNull(result.goal)
        assertEquals(listOf("丁","辛"),plan.initial.map { it.identity.owner })
        assertEquals(listOf("丁" to "辛","辛" to "庚"),plan.movements.map { it.from.owner to it.to.owner })
        assertEquals(listOf(BigInteger.valueOf(3),BigInteger.valueOf(2)),plan.movements.map { it.amount })
        assertEquals(QuantityIdentity("辛","铅笔","支"),plan.query)
        assertNull(runtime.analyze(input.replace("辛有4支铅笔。",""),mode=LanguageMode.STRICT).quantityPlan)
    }

    @Test fun strictOvertAndTeacherBoundaryContracts() {
        val runtime = LanguageRuntime()
        assertNull(runtime.analyze(text,mode=LanguageMode.STRICT).quantityPlan)
        assertNotNull(runtime.analyze(text.replace("，给了","，甲给了"),mode=LanguageMode.STRICT).quantityPlan)
        val exposed = mutableListOf<LanguageStep>()
        val teacher = runtime.analyze("🙂 木 盒",teacherWords=listOf("🙂","木","盒"),observe=exposed::add)
        assertEquals(listOf("🙂","木","盒"),teacher.tokens.map { it.text })
        assertEquals(TextSpan(4,5,5,6),teacher.tokens.last().span)
        assertTrue(exposed.any { it.mechanism == "TEACHER-SEG" && it.disposition == "PRODUCED" })
        assertFalse(exposed.any { it.mechanism == "STCN-SEG" })
        assertEquals(LanguageStatus.REJECT,runtime.analyze("🙂 木 盒",teacherWords=listOf("🙂","木盒")).status)
        assertEquals(LanguageStatus.REJECT,runtime.analyze("甲乙",teacherWords=listOf("甲")).status)
    }

    @Test fun propositionsProjectExactScopedArguments() {
        val lexicon = LexicalPort { form ->
            if (form == "坚固") listOf(LexicalEntry(form,"ADJ","fixture","1","adjective",3)) else emptyList()
        }
        val runtime = LanguageRuntime(lexicon)
        val cases = listOf(
            Triple("台灯是一种灯具。",RelationKind.CLASSIFICATION,Scope.ASSERTED),
            Triple("木箱位于实验室。",RelationKind.LOCATION,Scope.ASSERTED),
            Triple("木箱不在实验室。",RelationKind.LOCATION,Scope.NEGATED),
            Triple("木箱可能在实验室。",RelationKind.LOCATION,Scope.MODAL),
            Triple("木箱在何处？",RelationKind.LOCATION,Scope.INTERROGATIVE),
            Triple("木箱很坚固。",RelationKind.ATTRIBUTE,Scope.ASSERTED),
        )
        for ((input,kind,scope) in cases) {
            val result = runtime.analyze(input)
            val p = assertNotNull(result.propositions.singleOrNull(),input + " " + result.reason)
            assertEquals(kind,p.kind,input)
            assertEquals(scope,p.scope,input)
            assertEquals(p.subject.text,input.substring(p.subject.span.startUtf16,p.subject.span.endUtf16))
            assertEquals(p.complement.text,input.substring(p.complement.span.startUtf16,p.complement.span.endUtf16))
            assertNull(result.quantityPlan,input)
        }
        assertTrue(runtime.analyze("木箱在编写材料。").propositions.isEmpty())
        assertTrue(runtime.analyze("木箱位于实验室。",setOf("SL2-RELATION")).propositions.isEmpty())
    }

    @Test fun provenanceContainsBothWinningAndCompetingCalculations() {
        val trace = mutableListOf<LanguageStep>()
        val result = LanguageRuntime().analyze(text,observe=trace::add)
        val producers = mutableSetOf<String>()
        for (entry in trace) {
            assertTrue(entry.inputs.all { it in producers },entry.toString())
            if (entry.output.isNotEmpty()) {
                assertTrue(producers.add(entry.output),entry.output)
                assertTrue(entry.output != entry.contentHash)
            }
        }
        val paths = trace.filter { it.mechanism == "STCN-SEG" && it.output.isNotEmpty() }
        assertTrue(paths.size > 1)
        assertTrue(paths.all { path -> trace.any { it.mechanism == "LANGUAGE-PATH-RESULT" && path.output in it.inputs } })
        assertTrue(trace.any { it.mechanism.startsWith("GSC-RULE:") && it.inputs.isNotEmpty() })
        assertEquals(result.projectionOccurrence,trace.last().output)
    }

}

