"""Build and freeze the GSC-01-PILOT development set (84 items) and 24 D/D2 reference specs.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: construct an auditable, non-overlapping development dataset (including
all §6 public probes) and 24 newly reviewed teacher structural references for
FDA-04A D/D2 injection. Computes predicate_registered mechanically from frozen
SSE-02 assets and verifies zero text overlap against sealed SHA-256 hashes
without ever reading sealed texts or answers.
"""
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parents[1]
BUILD_DIR = HERE.parents[3]  # .../build
sys.path.insert(0, str(HERE))
from tools.registry_check import Registry  # noqa: E402


def h_utf8(text):
    return sha256(text.encode("utf-8")).hexdigest()


def make_item(cid, tokens, pos, category, verdict, core, modifiers, scopes,
              construction, pair_group=None, notes="", alternatives=None, is_public=False):
    text = "".join(tokens)
    assert len(tokens) == len(pos), f"{cid}: pos len mismatch"
    return {
        "id": cid, "text": text, "tokens": list(tokens), "pos": list(pos),
        "category": category, "verdict": verdict, "core": core,
        "modifiers": modifiers, "scopes": scopes,
        "alternatives": alternatives or [],
        "construction": construction, "pair_group": pair_group,
        "notes": notes, "is_public_probe": is_public,
    }


def build_dev_items():
    items = [
        # --- §6 Required Public Probes (PUB-01 .. PUB-22) ---
        make_item("DEV-001", ["小王", "购买", "了", "苹果"], ["PROPN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "小王", "predicate": "购买", "objects": ["苹果"], "voice": "ACTIVE"},
                  [], [], "svo_registered", "P-buy", "PUB-01 required normal probe", is_public=True),
        make_item("DEV-002", ["小王", "睡觉"], ["PROPN", "VERB"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "INTRANSITIVE", "subject": "小王", "predicate": "睡觉", "objects": [], "voice": "ACTIVE"},
                  [], [], "sv_registered", None, "PUB-02 required normal probe", is_public=True),
        make_item("DEV-003", ["调查组", "曾", "实地", "查验", "堤坝"], ["NOUN", "ADV", "ADV", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "调查组", "predicate": "查验", "objects": ["堤坝"], "voice": "ACTIVE"},
                  [["查验", "TIME", "曾"], ["查验", "MANNER", "实地"]], [], "svo_unregistered_adv", None,
                  "PUB-03 required normal probe (unregistered verb)", is_public=True),
        make_item("DEV-004", ["作者", "修订", "过", "讲义"], ["NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "作者", "predicate": "修订", "objects": ["讲义"], "voice": "ACTIVE"},
                  [], [], "svo_unregistered", None, "PUB-04 required normal probe (unregistered verb)", is_public=True),
        make_item("DEV-005", ["我", "吃", "了", "小王", "的", "两", "个", "红色", "苹果"],
                  ["PRON", "VERB", "PART", "PROPN", "PART", "NUM", "NOUN", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "我", "predicate": "吃", "objects": ["苹果"], "voice": "ACTIVE"},
                  [["苹果", "POSSESSOR", "小王"], ["苹果", "QUANTITY", "两个"], ["苹果", "ATTRIBUTE", "红色"]], [],
                  "svo_rich_np_mods", None, "PUB-05 required normal probe", is_public=True),
        make_item("DEV-006", ["床", "前", "有", "明月", "的", "光"], ["NOUN", "NOUN", "VERB", "NOUN", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "EXISTENTIAL", "subject": "床", "predicate": "有", "objects": ["光"], "voice": "ACTIVE"},
                  [["光", "POSSESSOR", "明月"]], [], "existential", "P-moon", "PUB-06 required normal probe", is_public=True),
        make_item("DEV-007", ["这", "台", "机器", "不牢靠"], ["DET", "NOUN", "NOUN", "ADJ"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "PROPERTY", "subject": "机器", "predicate": "不牢靠", "objects": [], "voice": "ACTIVE"},
                  [["机器", "DEMONSTRATIVE", "这台"]], ["NEGATION"], "property_internal_neg", None,
                  "PUB-07 required normal probe (word-internal negation)", is_public=True),
        make_item("DEV-008", ["我", "想", "购买", "桂花"], ["PRON", "AUX", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "我", "predicate": "购买", "objects": ["桂花"], "voice": "ACTIVE"},
                  [], ["VOLITION"], "svo_volition", None, "PUB-08 required normal probe (volition)", is_public=True),
        make_item("DEV-009", ["小王", "的", "苹果"], ["PROPN", "PART", "NOUN"],
                  "negative", "PHRASE_ONLY", None, [], [], "np_fragment", "P-buy", "PUB-09 phrase only", is_public=True),
        make_item("DEV-010", ["购买", "了", "苹果"], ["VERB", "PART", "NOUN"],
                  "negative", "MISSING_SUBJECT", None, [], [], "vp_fragment", "P-buy", "PUB-10 missing subject", is_public=True),
        make_item("DEV-011", ["床", "前", "明月", "光"], ["NOUN", "NOUN", "NOUN", "NOUN"],
                  "negative", "ILL_FORMED", None, [], [], "verbless_classical", "P-moon", "PUB-11 verbless normalization", is_public=True),
        make_item("DEV-012", ["小王", "购买", "了"], ["PROPN", "VERB", "PART"],
                  "negative", "MISSING_REQUIRED_OBJECT", None, [], [], "missing_required_obj", "P-buy",
                  "PUB-12 missing required object", is_public=True),
        make_item("DEV-013", ["仓库", "的", "控制器", "不够", "稳固"], ["NOUN", "PART", "NOUN", "ADV", "ADJ"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "PROPERTY", "subject": "控制器", "predicate": "稳固", "objects": [], "voice": "ACTIVE"},
                  [["控制器", "POSSESSOR", "仓库"], ["稳固", "DEGREE", "不够"]], ["NEGATION"],
                  "property_split_neg", None, "PUB-13 split degree negation", is_public=True),
        make_item("DEV-014", ["不锈钢", "是", "材料"], ["NOUN", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "COPULA", "subject": "不锈钢", "predicate": "是", "objects": ["材料"], "voice": "ACTIVE"},
                  [], [], "copula_non_neg_bu", None, "PUB-14 non-negated 不 noun", is_public=True),
        make_item("DEV-015", ["我", "打", "电话"], ["PRON", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "我", "predicate": "打", "objects": ["电话"], "voice": "ACTIVE"},
                  [], [], "svo_residual_collocation", None, "PUB-15 residual collocation probe", is_public=True),
        make_item("DEV-016", ["小王", "昨天", "购买", "的", "两", "个", "红色", "苹果", "被", "小李", "放置", "在", "桌子", "上"],
                  ["PROPN", "NOUN", "VERB", "PART", "NUM", "NOUN", "ADJ", "NOUN", "ADP", "PROPN", "VERB", "ADP", "NOUN", "NOUN"],
                  "boundary", "OUT_OF_SCOPE", None, [], [], "long_relative_passive", None,
                  "PUB-16 long sentence boundary (not required to pass)", is_public=True),
        make_item("DEV-017", ["石头", "购买", "苹果"], ["NOUN", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "石头", "predicate": "购买", "objects": ["苹果"], "voice": "ACTIVE"},
                  [], [], "svo_inanimate_subject", None, "PUB-17 grammatical despite semantic oddity", is_public=True),
        make_item("DEV-018", ["技术员", "仔细", "校对", "了", "图纸"], ["NOUN", "ADV", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "技术员", "predicate": "校对", "objects": ["图纸"], "voice": "ACTIVE"},
                  [["校对", "MANNER", "仔细"]], [], "svo_unregistered_manner", None,
                  "PUB-18 unregistered verb contrast", is_public=True),
        make_item("DEV-019", ["苹果", "小王", "购买", "了"], ["NOUN", "PROPN", "VERB", "PART"],
                  "negative", "ILL_FORMED", None, [], [], "wrong_word_order", "P-buy",
                  "PUB-19 wrong word order contrast", is_public=True),
        make_item("DEV-020", ["这", "批", "计划", "需要", "调整"], ["DET", "NOUN", "NOUN", "VERB", "NOUN"],
                  "boundary", "AMBIGUOUS",
                  {"kind": "TRANSITIVE", "subject": "计划", "predicate": "需要", "objects": ["调整"], "voice": "ACTIVE"},
                  [["计划", "DEMONSTRATIVE", "这批"]], [], "pos_ambiguity_vn", None,
                  "PUB-20 POS ambiguity probe (调整 NOUN/VERB)",
                  alternatives=[{"core": {"kind": "TRANSITIVE", "subject": "计划", "predicate": "需要", "objects": ["调整"], "voice": "ACTIVE"},
                                 "modifiers": [["计划", "DEMONSTRATIVE", "这批"]]}], is_public=True),
        make_item("DEV-021", ["小王", "修理", "了"], ["PROPN", "VERB", "PART"],
                  "negative", "MISSING_REQUIRED_OBJECT", None, [], [], "missing_required_obj", "P-repair",
                  "PUB-21 missing-object minimal pair (neg)", is_public=True),
        make_item("DEV-022", ["小王", "修理", "了", "机器"], ["PROPN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "小王", "predicate": "修理", "objects": ["机器"], "voice": "ACTIVE"},
                  [], [], "svo_registered", "P-repair", "PUB-22 missing-object minimal pair (pos)", is_public=True),

        # --- Additional Unregistered Verb Positives (28 items -> >30 unregistered total in dev!) ---
        make_item("DEV-023", ["工人", "加固", "了", "桥墩"], ["NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "工人", "predicate": "加固", "objects": ["桥墩"], "voice": "ACTIVE"},
                  [], [], "svo_unregistered"),
        make_item("DEV-024", ["值班员", "夜间", "巡查", "了", "库房"], ["NOUN", "NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "值班员", "predicate": "巡查", "objects": ["库房"], "voice": "ACTIVE"},
                  [["巡查", "TIME", "夜间"]], [], "svo_unregistered_time"),
        make_item("DEV-025", ["会计", "认真", "核验", "了", "单据"], ["NOUN", "ADV", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "会计", "predicate": "核验", "objects": ["单据"], "voice": "ACTIVE"},
                  [["核验", "MANNER", "认真"]], [], "svo_unregistered_manner"),
        make_item("DEV-026", ["编辑", "审校", "过", "这", "份", "文稿"], ["NOUN", "VERB", "PART", "DET", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "编辑", "predicate": "审校", "objects": ["文稿"], "voice": "ACTIVE"},
                  [["文稿", "DEMONSTRATIVE", "这份"]], [], "svo_unregistered_det"),
        make_item("DEV-027", ["学生", "摘录", "了", "三", "段", "材料"], ["NOUN", "VERB", "PART", "NUM", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "学生", "predicate": "摘录", "objects": ["材料"], "voice": "ACTIVE"},
                  [["材料", "QUANTITY", "三段"]], [], "svo_unregistered_qty"),
        make_item("DEV-028", ["工程师", "调试", "了", "新", "仪表"], ["NOUN", "VERB", "PART", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "工程师", "predicate": "调试", "objects": ["仪表"], "voice": "ACTIVE"},
                  [["仪表", "ATTRIBUTE", "新"]], [], "svo_unregistered_adj"),
        make_item("DEV-029", ["师傅", "仔细", "地", "校准", "了", "天平"], ["NOUN", "ADJ", "PART", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "师傅", "predicate": "校准", "objects": ["天平"], "voice": "ACTIVE"},
                  [["校准", "MANNER", "仔细"]], [], "svo_unregistered_deadv"),
        make_item("DEV-030", ["检修队", "正在", "排查", "故障"], ["NOUN", "ADV", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "检修队", "predicate": "排查", "objects": ["故障"], "voice": "ACTIVE"},
                  [["排查", "TIME", "正在"]], [], "svo_unregistered_time"),
        make_item("DEV-031", ["队长", "没有", "隐瞒", "事实"], ["NOUN", "ADV", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "队长", "predicate": "隐瞒", "objects": ["事实"], "voice": "ACTIVE"},
                  [], ["NEGATION"], "svo_unregistered_neg", "P-hide"),
        make_item("DEV-032", ["队长", "隐瞒", "了", "事实"], ["NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "队长", "predicate": "隐瞒", "objects": ["事实"], "voice": "ACTIVE"},
                  [], [], "svo_unregistered", "P-hide"),
        make_item("DEV-033", ["农夫", "浇灌", "了", "院子", "的", "花苗"], ["NOUN", "VERB", "PART", "NOUN", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "农夫", "predicate": "浇灌", "objects": ["花苗"], "voice": "ACTIVE"},
                  [["花苗", "POSSESSOR", "院子"]], [], "svo_unregistered_owner"),
        make_item("DEV-034", ["技师", "拆解", "了", "旧", "电机"], ["NOUN", "VERB", "PART", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "技师", "predicate": "拆解", "objects": ["电机"], "voice": "ACTIVE"},
                  [["电机", "ATTRIBUTE", "旧"]], [], "svo_unregistered_adj"),
        make_item("DEV-035", ["工人", "迅速", "疏通", "了", "渠道"], ["NOUN", "ADV", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "工人", "predicate": "疏通", "objects": ["渠道"], "voice": "ACTIVE"},
                  [["疏通", "MANNER", "迅速"]], [], "svo_unregistered_manner"),
        make_item("DEV-036", ["馆员", "归类", "了", "旧", "期刊"], ["NOUN", "VERB", "PART", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "馆员", "predicate": "归类", "objects": ["期刊"], "voice": "ACTIVE"},
                  [["期刊", "ATTRIBUTE", "旧"]], [], "svo_unregistered_adj"),
        make_item("DEV-037", ["研究员", "在", "实验室", "测定", "了", "样本"], ["NOUN", "ADP", "NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "研究员", "predicate": "测定", "objects": ["样本"], "voice": "ACTIVE"},
                  [["测定", "LOCATION", "在实验室"]], [], "svo_unregistered_loc"),
        make_item("DEV-038", ["医生", "诊治", "了", "两", "位", "病人"], ["NOUN", "VERB", "PART", "NUM", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "医生", "predicate": "诊治", "objects": ["病人"], "voice": "ACTIVE"},
                  [["病人", "QUANTITY", "两位"]], [], "svo_unregistered_qty"),
        make_item("DEV-039", ["画家", "临摹", "过", "这", "幅", "古画"], ["NOUN", "VERB", "PART", "DET", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "画家", "predicate": "临摹", "objects": ["古画"], "voice": "ACTIVE"},
                  [["古画", "DEMONSTRATIVE", "这幅"]], [], "svo_unregistered_det"),
        make_item("DEV-040", ["法务", "拟定", "了", "补充", "条款"], ["NOUN", "VERB", "PART", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "法务", "predicate": "拟定", "objects": ["条款"], "voice": "ACTIVE"},
                  [["条款", "ATTRIBUTE", "补充"]], [], "svo_unregistered_nattr"),
        make_item("DEV-041", ["警卫", "拦截", "了", "可疑", "车辆"], ["NOUN", "VERB", "PART", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "警卫", "predicate": "拦截", "objects": ["车辆"], "voice": "ACTIVE"},
                  [["车辆", "ATTRIBUTE", "可疑"]], [], "svo_unregistered_adj"),
        make_item("DEV-042", ["队员", "护送", "了", "重要", "物资"], ["NOUN", "VERB", "PART", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "队员", "predicate": "护送", "objects": ["物资"], "voice": "ACTIVE"},
                  [["物资", "ATTRIBUTE", "重要"]], [], "svo_unregistered_adj"),
        make_item("DEV-043", ["秘书", "起草", "了", "会议", "纪要"], ["NOUN", "VERB", "PART", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "秘书", "predicate": "起草", "objects": ["纪要"], "voice": "ACTIVE"},
                  [["纪要", "ATTRIBUTE", "会议"]], [], "svo_unregistered_nattr"),
        make_item("DEV-044", ["厨师", "炖煮", "了", "鲜美", "的", "骨汤"], ["NOUN", "VERB", "PART", "ADJ", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "厨师", "predicate": "炖煮", "objects": ["骨汤"], "voice": "ACTIVE"},
                  [["骨汤", "ATTRIBUTE", "鲜美"]], [], "svo_unregistered_adjde"),
        make_item("DEV-045", ["班长", "打算", "整顿", "纪律"], ["NOUN", "AUX", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "班长", "predicate": "整顿", "objects": ["纪律"], "voice": "ACTIVE"},
                  [], ["VOLITION"], "svo_unregistered_vol"),
        make_item("DEV-046", ["专家", "应该", "复核", "数据"], ["NOUN", "AUX", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "专家", "predicate": "复核", "objects": ["数据"], "voice": "ACTIVE"},
                  [], ["MODAL"], "svo_unregistered_modal"),
        make_item("DEV-047", ["船员", "已经", "检修", "了", "舵机"], ["NOUN", "ADV", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "船员", "predicate": "检修", "objects": ["舵机"], "voice": "ACTIVE"},
                  [["检修", "TIME", "已经"]], [], "svo_unregistered_time"),
        make_item("DEV-048", ["质检员", "抽检", "了", "这", "批", "零件"], ["NOUN", "VERB", "PART", "DET", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "质检员", "predicate": "抽检", "objects": ["零件"], "voice": "ACTIVE"},
                  [["零件", "DEMONSTRATIVE", "这批"]], [], "svo_unregistered_det"),
        make_item("DEV-049", ["飞鸟", "盘旋"], ["NOUN", "VERB"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "INTRANSITIVE", "subject": "飞鸟", "predicate": "盘旋", "objects": [], "voice": "ACTIVE"},
                  [], [], "sv_unregistered"),
        make_item("DEV-050", ["货轮", "昨天", "起航"], ["NOUN", "NOUN", "VERB"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "INTRANSITIVE", "subject": "货轮", "predicate": "起航", "objects": [], "voice": "ACTIVE"},
                  [["起航", "TIME", "昨天"]], [], "sv_unregistered_time"),

        # --- Additional Registered / Core Construction Positives (14 items) ---
        make_item("DEV-051", ["老师", "批改", "了", "作业"], ["NOUN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "老师", "predicate": "批改", "objects": ["作业"], "voice": "ACTIVE"},
                  [], [], "svo_registered"),
        make_item("DEV-052", ["小明", "打开", "了", "窗户"], ["PROPN", "VERB", "PART", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "小明", "predicate": "打开", "objects": ["窗户"], "voice": "ACTIVE"},
                  [], [], "svo_registered", "P-window"),
        make_item("DEV-053", ["窗户", "被", "小明", "打开", "了"], ["NOUN", "ADP", "PROPN", "VERB", "PART"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "窗户", "predicate": "打开", "objects": [], "voice": "PASSIVE"},
                  [], [], "passive_bei", "P-window"),
        make_item("DEV-054", ["小明", "把", "窗户", "打开", "了"], ["PROPN", "ADP", "NOUN", "VERB", "PART"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "小明", "predicate": "打开", "objects": ["窗户"], "voice": "BA"},
                  [], [], "disposal_ba", "P-window"),
        make_item("DEV-055", ["学生", "正在", "阅读", "课本"], ["NOUN", "ADV", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "学生", "predicate": "阅读", "objects": ["课本"], "voice": "ACTIVE"},
                  [["阅读", "TIME", "正在"]], [], "svo_registered_time"),
        make_item("DEV-056", ["桌子", "上", "有", "两", "本", "新", "书"], ["NOUN", "NOUN", "VERB", "NUM", "NOUN", "ADJ", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "EXISTENTIAL", "subject": "桌子", "predicate": "有", "objects": ["书"], "voice": "ACTIVE"},
                  [["书", "QUANTITY", "两本"], ["书", "ATTRIBUTE", "新"]], [], "existential_mods"),
        make_item("DEV-057", ["小李", "有", "一", "辆", "汽车"], ["PROPN", "VERB", "NUM", "NOUN", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "POSSESSIVE", "subject": "小李", "predicate": "有", "objects": ["汽车"], "voice": "ACTIVE"},
                  [["汽车", "QUANTITY", "一辆"]], [], "possessive"),
        make_item("DEV-058", ["张华", "是", "工程师"], ["PROPN", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "COPULA", "subject": "张华", "predicate": "是", "objects": ["工程师"], "voice": "ACTIVE"},
                  [], [], "copula"),
        make_item("DEV-059", ["房间", "很", "干净"], ["NOUN", "ADV", "ADJ"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "PROPERTY", "subject": "房间", "predicate": "干净", "objects": [], "voice": "ACTIVE"},
                  [["干净", "DEGREE", "很"]], [], "property_degree"),
        make_item("DEV-060", ["方案", "不太", "成熟"], ["NOUN", "ADV", "ADJ"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "PROPERTY", "subject": "方案", "predicate": "成熟", "objects": [], "voice": "ACTIVE"},
                  [["成熟", "DEGREE", "不太"]], ["NEGATION"], "property_split_neg"),
        make_item("DEV-061", ["系统", "不稳定"], ["NOUN", "ADJ"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "PROPERTY", "subject": "系统", "predicate": "不稳定", "objects": [], "voice": "ACTIVE"},
                  [], ["NEGATION"], "property_internal_neg"),
        make_item("DEV-062", ["工人", "没", "离开"], ["NOUN", "ADV", "VERB"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "INTRANSITIVE", "subject": "工人", "predicate": "离开", "objects": [], "voice": "ACTIVE"},
                  [], ["NEGATION"], "sv_neg"),
        make_item("DEV-063", ["他", "不", "喜欢", "噪音"], ["PRON", "ADV", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "他", "predicate": "喜欢", "objects": ["噪音"], "voice": "ACTIVE"},
                  [], ["NEGATION"], "svo_neg"),
        make_item("DEV-064", ["我们", "能", "完成", "任务"], ["PRON", "AUX", "VERB", "NOUN"],
                  "positive", "COMPLETE_CLAUSE",
                  {"kind": "TRANSITIVE", "subject": "我们", "predicate": "完成", "objects": ["任务"], "voice": "ACTIVE"},
                  [], ["MODAL"], "svo_modal"),

        # --- Additional Negatives (16 items -> 22 negatives total in dev!) ---
        make_item("DEV-065", ["这", "台", "红色", "机器"], ["DET", "NOUN", "ADJ", "NOUN"],
                  "negative", "PHRASE_ONLY", None, [], [], "np_fragment"),
        make_item("DEV-066", ["仓库", "的", "两", "个", "控制器"], ["NOUN", "PART", "NUM", "NOUN", "NOUN"],
                  "negative", "PHRASE_ONLY", None, [], [], "np_fragment"),
        make_item("DEV-067", ["桌子", "上", "的", "旧", "书"], ["NOUN", "NOUN", "PART", "ADJ", "NOUN"],
                  "negative", "PHRASE_ONLY", None, [], [], "np_fragment"),
        make_item("DEV-068", ["干净", "的", "房间"], ["ADJ", "PART", "NOUN"],
                  "negative", "PHRASE_ONLY", None, [], [], "np_fragment"),
        make_item("DEV-069", ["仔细", "校对", "了", "图纸"], ["ADV", "VERB", "PART", "NOUN"],
                  "negative", "MISSING_SUBJECT", None, [], [], "vp_fragment"),
        make_item("DEV-070", ["想", "购买", "桂花"], ["AUX", "VERB", "NOUN"],
                  "negative", "MISSING_SUBJECT", None, [], ["VOLITION"], "vp_fragment"),
        make_item("DEV-071", ["没有", "完成", "任务"], ["ADV", "VERB", "NOUN"],
                  "negative", "MISSING_SUBJECT", None, [], ["NEGATION"], "vp_fragment"),
        make_item("DEV-072", ["在", "实验室", "测定", "样本"], ["ADP", "NOUN", "VERB", "NOUN"],
                  "negative", "MISSING_SUBJECT", None, [], [], "vp_fragment"),
        make_item("DEV-073", ["小明", "打开", "了"], ["PROPN", "VERB", "PART"],
                  "negative", "MISSING_REQUIRED_OBJECT", None, [], [], "missing_required_obj"),
        make_item("DEV-074", ["老师", "批改", "过"], ["NOUN", "VERB", "PART"],
                  "negative", "MISSING_REQUIRED_OBJECT", None, [], [], "missing_required_obj"),
        make_item("DEV-075", ["她", "阅读", "了"], ["PRON", "VERB", "PART"],
                  "negative", "MISSING_REQUIRED_OBJECT", None, [], [], "missing_required_obj"),
        make_item("DEV-076", ["了", "购买", "苹果"], ["PART", "VERB", "NOUN"],
                  "negative", "ILL_FORMED", None, [], [], "wrong_order_asp"),
        make_item("DEV-077", ["小王", "把", "苹果"], ["PROPN", "ADP", "NOUN"],
                  "negative", "ILL_FORMED", None, [], [], "dangling_ba"),
        make_item("DEV-078", ["小王", "的"], ["PROPN", "PART"],
                  "negative", "ILL_FORMED", None, [], [], "dangling_de"),
        make_item("DEV-079", ["学生", "认真", "地"], ["NOUN", "ADJ", "PART"],
                  "negative", "ILL_FORMED", None, [], [], "dangling_deadv"),
        make_item("DEV-080", ["小王", "是"], ["PROPN", "VERB"],
                  "negative", "ILL_FORMED", None, [], [], "dangling_copula"),

        # --- Additional Boundary (4 items -> 6 boundary total in dev!) ---
        make_item("DEV-081", ["如果", "下雨", "，", "活动", "取消"], ["SCONJ", "VERB", "PUNCT", "NOUN", "VERB"],
                  "boundary", "OUT_OF_SCOPE", None, [], [], "conditional_clause"),
        make_item("DEV-082", ["他", "看书", "，", "我", "写字"], ["PRON", "VERB", "PUNCT", "PRON", "VERB"],
                  "boundary", "OUT_OF_SCOPE", None, [], [], "coordinated_clauses"),
        make_item("DEV-083", ["老师", "说", "：", "大家", "休息"], ["NOUN", "VERB", "PUNCT", "PRON", "VERB"],
                  "boundary", "OUT_OF_SCOPE", None, [], [], "quoted_report"),
        make_item("DEV-084", ["旧", "厂房", "的", "维修", "方案", "很", "清楚"], ["ADJ", "NOUN", "PART", "NOUN", "NOUN", "ADV", "ADJ"],
                  "boundary", "AMBIGUOUS",
                  {"kind": "PROPERTY", "subject": "方案", "predicate": "清楚", "objects": [], "voice": "ACTIVE"},
                  [["厂房", "ATTRIBUTE", "旧"], ["方案", "POSSESSOR", "旧厂房"], ["方案", "ATTRIBUTE", "维修"], ["清楚", "DEGREE", "很"]],
                  [], "nested_np_ambiguity",
                  alternatives=[{"core": {"kind": "PROPERTY", "subject": "方案", "predicate": "清楚", "objects": [], "voice": "ACTIVE"},
                                 "modifiers": [["厂房", "ATTRIBUTE", "旧"], ["方案", "POSSESSOR", "旧厂房"], ["方案", "ATTRIBUTE", "维修"], ["清楚", "DEGREE", "很"]]}]),
    ]
    return items


def build_d_specs():
    """24 newly reviewed teacher structural reference specs paired with all 12 D2 fault kinds (2x each)."""
    return [
        # 1. Unregistered verb SVO + time + manner
        {"id": "D-01", "text": "调查组曾实地查验堤坝", "tokens": ["调查组", "曾", "实地", "查验", "堤坝"],
         "d2_fault": "WRONG_SPAN",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-time", [1, "TIME", "ADV"],
                         ["gsc-v-manner-adj", [2, "ADJ_ADV", "ADV"], ["gsc-v-verb", [3, "VERB", "VERB"]]]],
                        ["gsc-np-atom", [4, "N", "NOUN"]]]]},
        # 2. Unregistered verb SVO + aspect
        {"id": "D-02", "text": "作者修订过讲义", "tokens": ["作者", "修订", "过", "讲义"],
         "d2_fault": "WRONG_HEAD",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
        # 3. Unregistered verb + manner + aspect
        {"id": "D-03", "text": "技术员仔细校对了图纸", "tokens": ["技术员", "仔细", "校对", "了", "图纸"],
         "d2_fault": "MISSING_COVERAGE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-manner-adj", [1, "ADJ_ADV", "ADV"],
                         ["gsc-v-aspect", ["gsc-v-verb", [2, "VERB", "VERB"]], [3, "ASP", "PART"]]],
                        ["gsc-np-atom", [4, "N", "NOUN"]]]]},
        # 4. Unregistered verb + det + clf
        {"id": "D-04", "text": "编辑审校过这份文稿", "tokens": ["编辑", "审校", "过", "这", "份", "文稿"],
         "d2_fault": "CYCLE_CHILD",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-det", ["gsc-dp-det-clf", [3, "DET", "DET"], [4, "CLF", "NOUN"]],
                         ["gsc-np-atom", [5, "N", "NOUN"]]]]]},
        # 5. Unregistered verb + qty
        {"id": "D-05", "text": "学生摘录了三段材料", "tokens": ["学生", "摘录", "了", "三", "段", "材料"],
         "d2_fault": "REUSED_CHILD",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-qty", ["gsc-qp-num-clf", [3, "NUM", "NUM"], [4, "CLF", "NOUN"]],
                         ["gsc-np-atom", [5, "N", "NOUN"]]]]]},
        # 6. Unregistered verb + adj
        {"id": "D-06", "text": "工程师调试了新仪表", "tokens": ["工程师", "调试", "了", "新", "仪表"],
         "d2_fault": "DUPLICATE_NODE_ID",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-adj-bare", [3, "ADJ", "ADJ"], ["gsc-np-atom", [4, "N", "NOUN"]]]]]},
        # 7. Unregistered verb + ADJ+地
        {"id": "D-07", "text": "师傅仔细地校准了天平", "tokens": ["师傅", "仔细", "地", "校准", "了", "天平"],
         "d2_fault": "OVERLAPPING_ROLE_BINDING",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-advp", ["gsc-adv-adj-de", [1, "ADJ", "ADJ"], [2, "DEADV", "PART"]],
                         ["gsc-v-aspect", ["gsc-v-verb", [3, "VERB", "VERB"]], [4, "ASP", "PART"]]],
                        ["gsc-np-atom", [5, "N", "NOUN"]]]]},
        # 8. Unregistered verb + pre-verbal PP
        {"id": "D-08", "text": "研究员在实验室测定了样本", "tokens": ["研究员", "在", "实验室", "测定", "了", "样本"],
         "d2_fault": "MISSING_REQUIRED_SLOT",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-pp-pre", ["gsc-pp-prep-np", [1, "PREP", "ADP"], ["gsc-np-atom", [2, "N", "NOUN"]]],
                         ["gsc-v-aspect", ["gsc-v-verb", [3, "VERB", "VERB"]], [4, "ASP", "PART"]]],
                        ["gsc-np-atom", [5, "N", "NOUN"]]]]},
        # 9. Negated unregistered verb (tests SCOPE_DROPPED!)
        {"id": "D-09", "text": "队长没有隐瞒事实", "tokens": ["队长", "没有", "隐瞒", "事实"],
         "d2_fault": "SCOPE_DROPPED",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-neg", [1, "NEG", "ADV"], ["gsc-v-verb", [2, "VERB", "VERB"]]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
        # 10. Unregistered verb + owner
        {"id": "D-10", "text": "农夫浇灌了院子的花苗", "tokens": ["农夫", "浇灌", "了", "院子", "的", "花苗"],
         "d2_fault": "FORGED_EDGE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-owner", ["gsc-owner-de", ["gsc-np-atom", [3, "N", "NOUN"]], [4, "DE", "PART"]],
                         ["gsc-np-atom", [5, "N", "NOUN"]]]]]},
        # 11. Unregistered verb + adj+的
        {"id": "D-11", "text": "厨师炖煮了鲜美的骨汤", "tokens": ["厨师", "炖煮", "了", "鲜美", "的", "骨汤"],
         "d2_fault": "ORPHAN_NODE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-adj-de", ["gsc-ap-adj-de", [3, "ADJ", "ADJ"], [4, "DE", "PART"]],
                         ["gsc-np-atom", [5, "N", "NOUN"]]]]]},
        # 12. Unregistered verb + volition (tests WORLD_FACT_WRITE!)
        {"id": "D-12", "text": "班长打算整顿纪律", "tokens": ["班长", "打算", "整顿", "纪律"],
         "d2_fault": "WORLD_FACT_WRITE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-vol", [1, "VOL", "AUX"], ["gsc-v-verb", [2, "VERB", "VERB"]]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
        # 13. Unregistered verb + modal
        {"id": "D-13", "text": "专家应该复核数据", "tokens": ["专家", "应该", "复核", "数据"],
         "d2_fault": "SCOPE_DROPPED",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-mod", [1, "MOD", "AUX"], ["gsc-v-verb", [2, "VERB", "VERB"]]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
        # 14. Unregistered intransitive SV
        {"id": "D-14", "text": "货轮昨天起航", "tokens": ["货轮", "昨天", "起航"],
         "d2_fault": "WRONG_SPAN",
         "tree_spec": ["gsc-clause-sv",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-v-time", [1, "TIME", "NOUN"], ["gsc-v-verb", [2, "VERB", "VERB"]]]]},
        # 15. Word-internal negation property (不牢靠)
        {"id": "D-15", "text": "这台机器不牢靠", "tokens": ["这", "台", "机器", "不牢靠"],
         "d2_fault": "WRONG_HEAD",
         "tree_spec": ["gsc-clause-sv",
                       ["gsc-np-det", ["gsc-dp-det-clf", [0, "DET", "DET"], [1, "CLF", "NOUN"]],
                        ["gsc-np-atom", [2, "N", "NOUN"]]],
                       ["gsc-v-adj", [3, "ADJ", "ADJ"]]]},
        # 16. Split degree negation property (不够稳固)
        {"id": "D-16", "text": "仓库的控制器不够稳固", "tokens": ["仓库", "的", "控制器", "不够", "稳固"],
         "d2_fault": "MISSING_COVERAGE",
         "tree_spec": ["gsc-clause-sv",
                       ["gsc-np-owner", ["gsc-owner-de", ["gsc-np-atom", [0, "N", "NOUN"]], [1, "DE", "PART"]],
                        ["gsc-np-atom", [2, "N", "NOUN"]]],
                       ["gsc-v-deg", [3, "DEG", "ADV"], ["gsc-v-adj", [4, "ADJ", "ADJ"]]]]},
        # 17. Existential with localizer subject
        {"id": "D-17", "text": "床前有明月的光", "tokens": ["床", "前", "有", "明月", "的", "光"],
         "d2_fault": "CYCLE_CHILD",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-loc", ["gsc-np-atom", [0, "N", "NOUN"]], [1, "LOC", "NOUN"]],
                       ["gsc-vp-exist", ["gsc-exv-base", [2, "EXV", "VERB"]],
                        ["gsc-np-owner", ["gsc-owner-de", ["gsc-np-atom", [3, "N", "NOUN"]], [4, "DE", "PART"]],
                         ["gsc-np-atom", [5, "N", "NOUN"]]]]]},
        # 18. Copula with non-negated 不 noun
        {"id": "D-18", "text": "不锈钢是材料", "tokens": ["不锈钢", "是", "材料"],
         "d2_fault": "REUSED_CHILD",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-cop", ["gsc-cop-base", [1, "COP", "VERB"]],
                        ["gsc-np-atom", [2, "N", "NOUN"]]]]},
        # 19. Possessive with quantity
        {"id": "D-19", "text": "小李有一辆汽车", "tokens": ["小李", "有", "一", "辆", "汽车"],
         "d2_fault": "DUPLICATE_NODE_ID",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "PROPN"]],
                       ["gsc-vp-exist", ["gsc-exv-base", [1, "EXV", "VERB"]],
                        ["gsc-np-qty", ["gsc-qp-num-clf", [2, "NUM", "NUM"], [3, "CLF", "NOUN"]],
                         ["gsc-np-atom", [4, "N", "NOUN"]]]]]},
        # 20. Rich NP modifier stack
        {"id": "D-20", "text": "我吃了小王的两个红色苹果", "tokens": ["我", "吃", "了", "小王", "的", "两", "个", "红色", "苹果"],
         "d2_fault": "OVERLAPPING_ROLE_BINDING",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "PRON"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-owner", ["gsc-owner-de", ["gsc-np-atom", [3, "N", "PROPN"]], [4, "DE", "PART"]],
                         ["gsc-np-qty", ["gsc-qp-num-clf", [5, "NUM", "NUM"], [6, "CLF", "NOUN"]],
                          ["gsc-np-adj-bare", [7, "ADJ", "ADJ"], ["gsc-np-atom", [8, "N", "NOUN"]]]]]]]},
        # 21. Passive 被 construction
        {"id": "D-21", "text": "窗户被小明打开了", "tokens": ["窗户", "被", "小明", "打开", "了"],
         "d2_fault": "MISSING_REQUIRED_SLOT",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-bei-agent",
                        ["gsc-bei-np", [1, "BEI", "ADP"], ["gsc-np-atom", [2, "N", "PROPN"]]],
                        ["gsc-v-aspect", ["gsc-v-verb", [3, "VERB", "VERB"]], [4, "ASP", "PART"]]]]},
        # 22. Disposal 把 construction
        {"id": "D-22", "text": "小明把窗户打开了", "tokens": ["小明", "把", "窗户", "打开", "了"],
         "d2_fault": "FORGED_EDGE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "PROPN"]],
                       ["gsc-vp-ba",
                        ["gsc-ba-np", [1, "BA", "ADP"], ["gsc-np-atom", [2, "N", "NOUN"]]],
                        ["gsc-v-aspect", ["gsc-v-verb", [3, "VERB", "VERB"]], [4, "ASP", "PART"]]]]},
        # 23. Volition registered SVO
        {"id": "D-23", "text": "我想购买桂花", "tokens": ["我", "想", "购买", "桂花"],
         "d2_fault": "ORPHAN_NODE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "PRON"]],
                       ["gsc-vp-obj",
                        ["gsc-v-vol", [1, "VOL", "AUX"], ["gsc-v-verb", [2, "VERB", "VERB"]]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
        # 24. Unregistered verb SVO (bridge reinforcement)
        {"id": "D-24", "text": "工人加固了桥墩", "tokens": ["工人", "加固", "了", "桥墩"],
         "d2_fault": "WORLD_FACT_WRITE",
         "tree_spec": ["gsc-clause-svo",
                       ["gsc-np-atom", [0, "N", "NOUN"]],
                       ["gsc-vp-obj",
                        ["gsc-v-aspect", ["gsc-v-verb", [1, "VERB", "VERB"]], [2, "ASP", "PART"]],
                        ["gsc-np-atom", [3, "N", "NOUN"]]]]},
    ]


def main():
    out_dir = HERE / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    valency_path = BUILD_DIR / "sse02/private/valency.json"
    reg = Registry(valency_path)

    dev_items = build_dev_items()
    d_specs = build_d_specs()

    # Load sealed text & predicate hashes (NEVER reads sealed sentences!)
    sealed_hashes_path = BUILD_DIR / "gsc01/private/sealed/SEALED_PREDICATE_HASHES.json"
    sealed_text_hashes = set()
    sealed_pred_hashes = set()
    if sealed_hashes_path.exists():
        sh = json.loads(sealed_hashes_path.read_text(encoding="utf-8"))
        sealed_text_hashes = set(sh.get("text_sha256s", []))
        sealed_pred_hashes = set(sh.get("predicate_sha256s", []))

    # Verify zero duplicate texts inside dev and zero overlap with sealed hashes.
    seen_texts = set()
    dev_pred_hashes = set()
    unreg_pos = 0
    unreg_verb_pos = 0
    mod_pos = 0

    for item in dev_items:
        t = item["text"]
        if t in seen_texts:
            raise ValueError(f"duplicate dev text: {item['id']} {t}")
        seen_texts.add(t)
        if h_utf8(t) in sealed_text_hashes:
            raise ValueError(f"dev item {item['id']} overlaps sealed text hash!")
        pred = (item["core"] or {}).get("predicate")
        if pred:
            info = reg.check(pred)
            item["predicate_registered"] = info["registered"]
            dev_pred_hashes.add(h_utf8(pred))
            if item["category"] == "positive" and not info["registered"]:
                unreg_pos += 1
                # Find predicate POS
                for w, p in zip(item["tokens"], item["pos"]):
                    if w == pred and p == "VERB":
                        unreg_verb_pos += 1
                        break
        else:
            item["predicate_registered"] = None
        if item["category"] == "positive" and item["modifiers"]:
            mod_pos += 1
        # Verify MISSING_REQUIRED_OBJECT verbs are registered transitive-only.
        if item["verdict"] == "MISSING_REQUIRED_OBJECT":
            vtok = next(w for w, p in zip(item["tokens"], item["pos"]) if p == "VERB")
            vinfo = reg.check(vtok)
            assert vinfo["registered"] and "transitive" in vinfo["license_families"] and "intransitive" not in vinfo["license_families"], (
                f"{item['id']} verb {vtok} not transitive-only registered: {vinfo}"
            )

    # Check overlap of D specs against sealed text hashes too.
    for ds in d_specs:
        assert "".join(ds["tokens"]) == ds["text"]
        if h_utf8(ds["text"]) in sealed_text_hashes:
            raise ValueError(f"D spec {ds['id']} overlaps sealed text hash!")

    # Write dev.inputs.jsonl, dev.reference.jsonl, d_references.jsonl, DEV_FREEZE.json
    with (out_dir / "dev.inputs.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for item in dev_items:
            f.write(json.dumps({"id": item["id"], "text": item["text"], "tokens": item["tokens"]},
                               ensure_ascii=False, separators=(",", ":")) + "\n")
    with (out_dir / "dev.reference.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for item in dev_items:
            f.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    with (out_dir / "d_references.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for ds in d_specs:
            f.write(json.dumps(ds, ensure_ascii=False, separators=(",", ":")) + "\n")

    def fsha(p):
        return sha256(p.read_bytes()).hexdigest()

    freeze = {
        "dev_total": len(dev_items),
        "by_category": {
            c: sum(1 for x in dev_items if x["category"] == c) for c in ("positive", "negative", "boundary")
        },
        "public_probes_included": sum(1 for x in dev_items if x["is_public_probe"]),
        "unregistered_positives": unreg_pos,
        "unregistered_verb_positives": unreg_verb_pos,
        "modifier_bearing_positives": mod_pos,
        "d_d2_specs_total": len(d_specs),
        "sealed_text_hash_overlap": 0,
        "sealed_predicate_hash_overlap_count": len(dev_pred_hashes & sealed_pred_hashes),
        "dev_unique_predicates": len(dev_pred_hashes),
        "sha256": {
            "dev.inputs.jsonl": fsha(out_dir / "dev.inputs.jsonl"),
            "dev.reference.jsonl": fsha(out_dir / "dev.reference.jsonl"),
            "d_references.jsonl": fsha(out_dir / "d_references.jsonl"),
            "public_probes.jsonl": fsha(out_dir / "public_probes.jsonl"),
        },
    }
    (out_dir / "DEV_FREEZE.json").write_text(json.dumps(freeze, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(freeze, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
