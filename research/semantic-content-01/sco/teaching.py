"""Compose authored semantic lessons and preserve instructional provenance.

Codex, 2026-12-01. Surface realization and gold both descend from reviewed
lesson contracts. The output is synthetic instruction, not corpus annotation
or an independent accuracy test.
"""
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json

TEACHER = "OA:SC01:TEACHER:semantic-lesson-contracts"
VERSION = "1.0.0"


@dataclass(frozen=True)
class Frame:
    predicate: str
    agent_role: str
    object_role: str
    objects: tuple
    rival: str
    family: str

    def event(self, actor, target):
        return {"kind": "EVENT", "predicate": self.predicate,
                "roles": {self.agent_role: actor, self.object_role: target}}

    def text(self, actor, target):
        return actor + self.predicate + target


FRAMES = (
    Frame("拿走", "actor", "theme", ("票", "包裹", "笔记本"), "开会", "removal"),
    Frame("打开", "actor", "theme", ("盒子", "门", "柜子"), "合唱", "opening"),
    Frame("关上", "actor", "theme", ("窗户", "门", "柜子"), "睡觉", "closing"),
    Frame("捡起", "actor", "theme", ("钥匙", "纸鹤", "地图"), "惊讶", "pickup"),
    Frame("整理", "actor", "theme", ("报告", "作业", "文件"), "迁徙", "arrangement"),
    Frame("推", "actor", "theme", ("桌子", "椅子", "箱子"), "犹豫", "contact"),
    Frame("搬", "mover", "theme", ("木匣", "椅子", "柜子"), "毕业", "relocation"),
    Frame("收起", "actor", "theme", ("照片", "海报", "地图"), "失眠", "storage"),
    Frame("写", "writer", "theme", ("报告", "信件", "作业"), "反驳", "creation"),
    Frame("阅读", "reader", "theme", ("书籍", "教材", "小说"), "流动", "reading"),
    Frame("买", "buyer", "theme", ("票", "手机", "花瓶"), "发烧", "acquisition"),
    Frame("归还", "returner", "theme", ("词典", "地图", "笔记本"), "上课", "return"),
    Frame("收到", "recipient", "theme", ("包裹", "信件", "礼物"), "落雨", "receipt"),
    Frame("看见", "experiencer", "theme", ("小猫", "花瓶", "纸鹤"), "倦怠", "perception"),
    Frame("喜欢", "experiencer", "stimulus", ("香蕉", "桃子", "教材"), "损坏", "preference"),
    Frame("喝", "actor", "theme", ("牛奶", "茶", "水"), "离开", "consumption-drink"),
    Frame("吃", "actor", "theme", ("面包", "香蕉", "橘子"), "停电", "consumption-food"),
    Frame("擦", "actor", "theme", ("桌子", "玻璃", "门"), "打雷", "cleaning"),
    Frame("检查", "inspector", "theme", ("包裹", "器材", "车票"), "熟睡", "inspection"),
    Frame("修理", "repairer", "artifact", ("自行车", "钟表", "收音机"), "迟到", "repairing"),
    Frame("种植", "cultivator", "plant", ("树苗", "蔬菜", "水稻"), "退休", "cultivation"),
    Frame("保存", "keeper", "theme", ("文档", "照片", "证件"), "下雪", "retention"),
    Frame("填写", "writer", "theme", ("表格", "申请表", "凭证"), "流泪", "completion"),
    Frame("观察", "observer", "theme", ("树苗", "昆虫", "云朵"), "下降", "monitoring"),
)

MODES = (
    ("DIRECT", "", None),
    ("PERFECTIVE", "了", "PERFECTIVE"),
    ("NEG", "没有", "NEGATION"),
    ("MAY", "可能", "POSSIBILITY"),
    ("MAY_NOT", "可能没", ("POSSIBILITY", "NEGATION")),
    ("MUST", "必须", "NECESSITY"),
    ("SHOULD_NOT", "不应该", ("NEGATION", "OBLIGATION")),
    ("NOT_MUST", "不必", ("NEGATION", "NECESSITY")),
)
SPEAKERS = ("小王", "小李", "张三", "小红")


def surface_hash(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def operator(name, body):
    return {"kind": "OPERATOR", "operator": name, "body": body}


def clause(frame, actor, obj, mode):
    kind, marker, effect = mode
    ir = frame.event(actor, obj)
    if kind == "PERFECTIVE":
        ir["aspect"] = effect
        return actor + frame.predicate + marker + obj, ir
    if effect:
        for name in reversed(effect if isinstance(effect, tuple) else (effect,)):
            ir = operator(name, ir)
    return actor + marker + frame.predicate + obj, ir


def annotated(text, meaning, family, intent, *, split="DEVELOPMENT"):
    return {"annotation_id": "OA:SC01:ANNOTATION:" + surface_hash(text)[:24],
            "text": text, "semantic_ir": meaning, "family": family, "intent": intent,
            "content_origin": "TEACHER_CURATED", "text_origin": "SYNTHETIC",
            "gold_scope": "authored semantic contract", "evidence_id": TEACHER,
            "version": VERSION, "split": split}


def contrast_pairs():
    changed = (
        (MODES[0], MODES[2], "affirmation_vs_negation"),
        (MODES[0], MODES[1], "unmarked_vs_perfective"),
        (MODES[2], MODES[4], "negation_vs_possibility_of_negation"),
        (MODES[3], MODES[5], "possible_vs_necessary"),
        (MODES[5], MODES[7], "required_vs_not_required"),
        (MODES[4], MODES[6], "possible_negation_vs_prohibition"),
        (MODES[1], MODES[3], "completed_vs_possible"),
        (MODES[0], MODES[6], "positive_vs_negative_deontic"),
        (MODES[3], MODES[4], "polarity_under_modality"),
        (MODES[5], MODES[6], "obligation_strength_and_polarity"),
        (MODES[1], MODES[2], "completed_vs_absent_event"),
        (MODES[6], MODES[7], "obligation_polarity_vs_lack_of_necessity"),
    )
    for frame_index, frame in enumerate(FRAMES):
        for nth, target in enumerate(frame.objects):
            actor = SPEAKERS[(frame_index + nth) % len(SPEAKERS)]
            for left, right, label in changed:
                a, ir_a = clause(frame, actor, target, left)
                b, ir_b = clause(frame, actor, target, right)
                yield pair(frame, label, annotated(a + "。", ir_a, frame.family, left[0]),
                           annotated(b + "。", ir_b, frame.family, right[0]))
            src, dst = actor, SPEAKERS[(frame_index + nth + 1) % len(SPEAKERS)]
            a, b = frame.text(src, target), frame.text(dst, target)
            yield pair(frame, "changed_event_actor", annotated(a + "。", frame.event(src, target), frame.family, "A"),
                       annotated(b + "。", frame.event(dst, target), frame.family, "B"))
            obj_b = frame.objects[(nth + 1) % len(frame.objects)]
            b = frame.text(src, obj_b)
            yield pair(frame, "changed_event_participant",
                       annotated(a + "。", frame.event(src, target), frame.family, "A"),
                       annotated(b + "。", frame.event(src, obj_b), frame.family, "B"))
            uncompleted = frame.text(src, target)
            question = {"kind": "QUESTION", "operator": "POLAR", "body": frame.event(src, target)}
            yield pair(frame, "assertion_vs_polar_question",
                       annotated(uncompleted + "。", frame.event(src, target), frame.family, "assertion"),
                       annotated(uncompleted + "吗？", question, frame.family, "question"))


def pair(frame, taxonomy, left, right):
    identity = "OA:SC01:PAIR:" + surface_hash((left["text"], right["text"], taxonomy))[:24]
    if left["semantic_ir"] == right["semantic_ir"]:
        raise ValueError("a contrast must alter the semantic contract")
    return {"pair_id": identity, "family": frame.family, "contrast": taxonomy,
            "left": left["annotation_id"], "right": right["annotation_id"], "_items": (left, right)}


def dialogues():
    """Interleave distinct predicate families and distinguish speaker commitments."""
    for number, (a, b) in enumerate(combinations(FRAMES, 2)):
        actor, peer = SPEAKERS[number % 4], SPEAKERS[(number + 1) % 4]
        x, y = a.objects[number % 3], b.objects[(number // 3) % 3]
        for mode in ("TOPIC_SHIFT", "EPISODE_SEQUENCE", "REPAIR_FACT", "CLARIFY_AGENT"):
            first, ir_a = clause(a, actor, x, MODES[1])
            if mode == "TOPIC_SHIFT":
                second, ir_b = clause(b, peer, y, MODES[2])
                third = "是谁" + a.predicate + x + "的？"
                final_ir = {"kind": "QUESTION", "operator": "WH", "query_role": a.agent_role,
                            "body": a.event(None, x), "antecedent": actor}
            elif mode == "EPISODE_SEQUENCE":
                second, ir_b = clause(b, actor, y, MODES[1])
                third = "先" + first + "，随后" + second + "。"
                final_ir = {"kind": "DISCOURSE", "relation": "SEQUENCE", "left": ir_a, "right": ir_b}
            elif mode == "CLARIFY_AGENT":
                second, ir_b = clause(b, peer, y, MODES[1])
                question = "他" + a.predicate + x + "了吗？"
                third = question
                final_ir = {"kind": "CLARIFICATION_NEEDED", "status": "AMBIGUOUS",
                            "alternatives": [a.event(actor, x), a.event(peer, x)]}
            else:
                new = a.objects[(a.objects.index(x) + 1) % 3]
                second, revised = clause(a, actor, new, MODES[1])
                ir_b = {"kind": "REPAIR", "replaces": ir_a, "replacement": revised}
                second = "不对，" + second
                third = "后来" + b.text(actor, y) + "。"
                final_ir = {"kind": "DISCOURSE_POINT", "relation": "AFTER_CORRECTION",
                            "body": b.event(actor, y), "context": revised}
            split = "PROJECT_TEST" if mode == "REPAIR_FACT" and number % 7 == 0 else "DEVELOPMENT"
            turns = (annotated(first + "。", ir_a, a.family, "establish", split=split),
                     annotated(second + "。", ir_b, b.family, mode, split=split),
                     annotated(third, final_ir, b.family, mode, split=split))
            yield {"dialogue_id": "OA:SC01:DIALOGUE:" + surface_hash(tuple(row["text"] for row in turns))[:24],
                   "origin": "SYNTHETIC", "family": mode, "split": split,
                   "predicate_pair": [a.family, b.family], "turns": list(turns)}


def nested_lessons():
    links = (
        ("因为", "，所以", "CAUSE"), ("如果", "，那么", "CONDITION"),
        ("虽然", "，但是", "CONCESSION"), ("只有", "，才", "NECESSARY_CONDITION"),
        ("在", "之前，", "BEFORE"), ("即使", "，也", "CONCESSIVE_CONDITION"),
        ("不是", "，而是", "CORRECTIVE_CONTRAST"),
    )
    for number, (a, b) in enumerate(combinations(FRAMES, 2)):
        for start, end, relation in links:
            actor, peer = SPEAKERS[number % 4], SPEAKERS[(number + 1) % 4]
            obj_a, obj_b = a.objects[number % 3], b.objects[(number // 3) % 3]
            left, ir_a = clause(a, actor, obj_a, MODES[1 if relation == "CAUSE" else 0])
            right, ir_b = clause(b, peer, obj_b, MODES[3 if relation == "CONDITION" else 0])
            if relation == "BEFORE":
                ir_a, ir_b = ir_b, ir_a  # 在 L 之前 R means R before L.
            if relation == "CORRECTIVE_CONTRAST":
                ir_a = operator("NEGATION", ir_a)
            yield annotated(start + left + end + right + "。",
                            {"kind": "DISCOURSE", "relation": relation, "left": ir_a, "right": ir_b},
                            relation, "two-event scope")

