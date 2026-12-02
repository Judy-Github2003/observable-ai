"""Teacher-authored controlled stimuli and independently specified truth conditions.

Codex, 2026-12-02. Template instances are counted as synthetic requests, not
independent teacher references or natural corpus evidence. Split by surface
operator/construction families and inventory partitions before optimization.
"""
from itertools import product


PEOPLE = (("小林", "小周", "小陈", "小唐", "小冯", "小许", "姐姐", "哥哥", "老师", "学生"),
          ("小季", "小郑", "小郭", "小田", "小容", "小段", "弟弟", "妹妹", "工人", "演员"))
ACTIONS = (
    (("吃", "eat", ("苹果", "香蕉", "面包", "米饭", "橘子", "蛋糕", "青菜", "桃子")),
     ("喝", "drink", ("茶", "牛奶", "果汁", "咖啡", "水", "豆浆", "白粥", "柠檬水")),
     ("洗", "wash", ("衣服", "杯子", "碗", "盘子", "大衣", "帽子", "被单", "手帕")),
     ("拿", "take", ("箱子", "书", "钥匙", "雨伞", "文件", "筷子", "信封", "书包")),
     ("看", "see", ("照片", "地图", "报纸", "电影", "展览", "节目", "日记", "课本")),
     ("买", "buy", ("铅笔", "报纸", "鱼", "青菜", "鞋子", "毛巾", "围巾", "书架"))),
    (("吃", "eat", ("西瓜", "葡萄", "饼干", "稀饭", "草莓", "梨", "西红柿", "豆腐")),
     ("喝", "drink", ("泉水", "热茶", "汽水", "奶茶", "绿茶", "雪碧", "汤", "矿泉水")),
     ("洗", "wash", ("围裙", "桌布", "裤子", "袜子", "锅", "餐具", "车", "背包")),
     ("拿", "take", ("行李", "毛衣", "钢笔", "字典", "票据", "画册", "扇子", "杂志")),
     ("看", "see", ("电视", "风景", "演出", "图纸", "诗集", "菜单", "手册", "月亮")),
     ("买", "buy", ("橡皮", "篮子", "牛肉", "手套", "台灯", "餐巾", "旧书", "手表"))),
)


def ev(frame, actor, item):
    return {"predicate": frame, "roles": {"agent": actor, "theme": item}}


def operator(name, *args):
    return {"operator": name, "args": list(args)}


def logical_surfaces(split):
    # Each construct supplies both its surface composition and its expected
    # truth-conditional structure. Synonymic paraphrases are separate families.
    if split == "dev":
        return {
            "conditional-explicit": ("如果{a}，那么{b}。", "conditional"),
            "causal-preposed": ("因为{a}，所以{b}。", "cause"),
            "simultaneous": ("{a}的时候，{b}。", "overlap"),
            "coordination": ("{a}，而且{b}。", "and"),
            "disjunction": ("{a}，或者{b}。", "or"),
            "adversative": ("{a}，但是{b}。", "contrast"),
        }
    return {
        "conditional-sufficiency": ("只要{a}，{b}。", "conditional"),
        "causal-postposed": ("{b}，这是因为{a}。", "cause"),
        "temporal-after": ("{a}以后，{b}。", "before"),
        "concession": ("即使{a}，{b}。", "concession"),
        "coordination-additive": ("{a}，同时{b}。", "and"),
        "contrast-challenge": ("虽然{a}，但{b}。", "contrast"),
    }


def controlled_cases(case):
    for side, split in enumerate(("dev", "holdout")):
        people, actions = PEOPLE[side], ACTIONS[side]
        for i, (verb, frame, objects) in enumerate(actions):
            for actor, item in product(people, objects):
                positive = ev(frame, actor, item)
                rotated = people[(people.index(actor) + 3) % len(people)]
                partner_verb, partner_frame, partner_items = actions[(i + 1) % len(actions)]
                partner = partner_items[(people.index(actor) + objects.index(item)) % len(partner_items)]
                second = ev(partner_frame, rotated, partner)
                left_is_neg = (people.index(actor) + objects.index(item)) % 4 == 0
                left = operator("not", positive) if left_is_neg else positive
                a = f"{actor}{'没有' if left_is_neg else ''}{verb}{item}"
                b = f"{rotated}{partner_verb}{partner}"
                for family, (template, logic) in logical_surfaces(split).items():
                    key = f"{split}:{family}:{frame}:{actor}:{item}"
                    text = template.format(a=a, b=b)
                    yield case("complex_logic", split, "TEACHER-CONTROLLED", key, [text],
                               {"mode": "composed_graph", "graph": operator(logic, left, second),
                                "transfer": True, "realize": True}, cluster=family,
                               origin="SYNTHETIC", stratum="controlled_operator")
                for family, text in (
                    (("disposal", f"{actor}把{item}{verb}了。") if side == 0 else
                     ("marked_passive", f"{item}被{actor}{verb}了。")),
                    (("active", f"{actor}{verb}了{item}。") if side == 0 else
                     ("topic_fronting", f"{item}，{actor}{verb}了。")),
                ):
                    gold = {"mode": "full_event", "graph": positive, "construction": family,
                            "transfer": family != "active", "realize": True}
                    yield case("syntax_construction", split, "TEACHER-CONTROLLED",
                               f"{split}:{family}:{frame}:{actor}:{item}", [text], gold,
                               cluster=family, origin="SYNTHETIC", stratum="controlled_construction")
                for voice, text in (
                    (("progressive", f"{actor}正在{verb}{item}。") if side == 0 else
                     ("progressive_marker", f"{actor}正{verb}着{item}。")),
                    (("experiential", f"{actor}{verb}过{item}。") if side == 0 else
                     ("result_sequence", f"{actor}{verb}完了{item}。")),
                ):
                    # Argument/predicate placement is checked here; aspect realization
                    # is a separate explicit field and cannot masquerade as exact IR.
                    yield case("predicate_roles", split, "TEACHER-CONTROLLED",
                               f"{split}:{voice}:{frame}:{actor}:{item}", [text],
                               {"mode": "event_roles", "graph": positive, "aspect_family": voice,
                                "transfer": True}, cluster=voice,
                               origin="SYNTHETIC", stratum="controlled_valency")
                for family, text, discourse in (
                    (("narrative", f"{a}。接着，{b}。", "before") if side == 0 else
                     ("reason_implicit_test", f"{b}。原因是，{a}。", "cause")),
                    (("alternative", f"{a}。不然，{b}。", "else") if side == 0 else
                     ("contrast_explicit_test", f"{a}。相比之下，{b}。", "contrast")),
                ):
                    yield case("discourse", split, "TEACHER-CONTROLLED",
                               f"{split}:{family}:{frame}:{actor}:{item}", [text],
                               {"mode": "composed_graph", "graph": operator(discourse, left, second),
                                "transfer": True, "realize": True}, cluster=family,
                               origin="SYNTHETIC", stratum="controlled_discourse")
                # The facts and question are a session, never three scored units.
                if side == 0:
                    turns = [f"{actor}{verb}了{item}。", f"{rotated}{partner_verb}了{partner}。", f"谁{verb}了{item}？"]
                    family = "binding-wh"
                else:
                    turns = [f"{actor}{verb}了{item}。", f"{rotated}{partner_verb}了{partner}。", f"{actor}{verb}了什么？"]
                    family = "theme-wh"
                yield case("dialogue_sessions", split, "TEACHER-CONTROLLED",
                           f"{split}:{family}:{frame}:{actor}:{item}", turns,
                           {"mode": "reference_dialogue", "first": positive, "second": second,
                            "answer": actor if side == 0 else item, "transfer": True},
                           cluster=family, origin="SYNTHETIC", stratum="controlled_dialogue")
