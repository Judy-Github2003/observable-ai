"""Codex, 2026-12-02. Train-only source-context compilation without retaining examples."""
from collections import Counter, defaultdict
import hashlib
import json


SCHEME = "SCVC02-MICLS-feature-ledger-R02"

# Teachers define context classes. Training only determines which source-local
# sense receives counterfactual evidence under those explicit features.
FEATURES = {
    "finance": ("银行", "贷款", "资金", "证券", "股票", "投资", "金额", "价格", "企业"),
    "food": ("菜", "吃", "喝", "饭", "煮", "蒸", "汤", "茶", "肉", "烹"),
    "transport": ("铁路", "火车", "公交", "汽车", "交通", "驾驶", "客车", "列车", "乘"),
    "place": ("这里", "那里", "地点", "处所", "周围", "所在", "城市", "地上", "位置"),
    "medical": ("医院", "医生", "疾病", "治疗", "症状", "患者", "病人", "手术", "药"),
    "organism": ("树", "鱼", "动物", "植物", "细菌", "生命", "鸟", "花"),
    "weather": ("天气", "气温", "风", "雨", "雪", "日照", "气候", "温度"),
    "teaching": ("词义", "学习", "学生", "老师", "学校", "教学", "教育", "课程", "教材"),
    "speech": ("说", "表示", "告诉", "声称", "解释", "询问", "回答", "讨论", "提问"),
    "belief": ("认为", "相信", "发现", "担心", "觉得", "可能", "知道", "希望", "理解"),
    "transfer": ("交给", "送给", "递给", "借给", "拿给", "给了", "提供", "归还"),
    "movement": ("到达", "进入", "离开", "走进", "移到", "前往", "转移", "旅行"),
    "reading": ("读", "看", "查阅", "阅读", "了解", "信息", "作者", "材料", "内容"),
    "modality": ("可能", "必须", "一定", "也许", "能够", "想要", "不一定", "肯定"),
    "negation": ("不是", "没有", "并不", "从未", "未曾", "不再", "不用", "不能", "不会"),
    "organization": ("公司", "政府", "机构", "组织", "部门", "委员会", "集团", "团队"),
    "sequence": ("以后", "以前", "之后", "之前", "随后", "接着", "同时", "期间"),
    "development": ("形成", "发展", "建设", "生产", "开展", "建立", "制造", "出现"),
}


def context_features(text, start, stop):
    """Describe a fixed neighboring window without retaining the window."""
    target = text[start:stop]
    regions = (("left", text[max(0, start - 10):start]), ("right", text[stop:stop + 10]))
    for direction, region in regions:
        for family, cues in FEATURES.items():
            if any(token != target and token in region for token in cues):
                yield f"{direction}:{family}"


def feature_overlay(database):
    """Aggregate only SC02's normalized training observations; never read heldout."""
    counts, origin = defaultdict(Counter), defaultdict(set)
    stats = Counter()
    ledger = database.execute(
        "SELECT id,body FROM knowledge WHERE source='MICLS' AND kind='WSD_CONTEXT_OBSERVATION' ORDER BY id")
    for row_id, body in ledger:
        record = json.loads(body)
        node = record["semantic_payload"]
        if sorted(node.get("source_splits", ())) != ["train"] or any(
            ref.get("source_split") != "train" for ref in record["source_lineage"]):
            stats["excluded_nontrain"] += 1
            continue
        stats["train_observations"] += 1
        if len(node["target_spans"]) != 1:
            stats["excluded_span"] += 1
            continue
        start, stop = node["target_spans"][0]
        if not 0 <= start < stop <= len(node["context"]):
            stats["excluded_span"] += 1
            continue
        form = node["form"]
        if node["context"][start:stop] != form:
            stats["excluded_span"] += 1
            continue
        signatures = tuple(context_features(node["context"], start, stop))
        labels = node["candidate_definitions"]
        if len({label["licensed_match"] for label in labels}) != 2 or not signatures:
            stats["excluded_no_positive_contrast"] += 1
            continue
        stats["contrastive_contexts_used"] += 1
        for label in labels:
            identity = hashlib.sha256(label["definition"].encode("utf-8")).hexdigest()
            verdict = "positive" if label["licensed_match"] else "negative"
            for signature in signatures:
                key = (form, signature)
                counts[key][(identity, verdict)] += 1
                ref = origin[(key, identity, verdict)]
                if len(ref) < 2:
                    ref.add(row_id)
    accepted = defaultdict(dict)
    for (form, signature), values in sorted(counts.items()):
        for identity, verdict in sorted(values):
            if verdict != "positive":
                continue
            positive = values[(identity, "positive")]
            negative = values[(identity, "negative")]
            if positive < 2 or positive < 4 * negative:
                continue
            counter_senses = {other for other, polarity in values if polarity == "negative" and other != identity}
            if not counter_senses:
                continue
            accepted[form].setdefault(signature, []).append({
                "sense": identity, "positive": positive, "negative": negative,
                "evidence": sorted(origin[((form, signature), identity, "positive")]),
                "counter_sense_count": len(counter_senses),
            })
            stats["compiled_contracts"] += 1
    stats["target_forms"] = len(accepted)
    return {"scheme": SCHEME, "feature_classes": len(FEATURES), "stats": dict(stats), "by_form": dict(accepted)}


def feature_choices(overlay, text, start, stop):
    """Rank source-local digests by bounded independent directional evidence."""
    form = text[start:stop]
    rules = overlay.get("by_form", {}).get(form, {})
    supported = defaultdict(lambda: {"score": 0, "support": set(), "features": set()})
    for feature in context_features(text, start, stop):
        for row in rules.get(feature, ()):
            choice = supported[row["sense"]]
            choice["score"] += 2 if row["positive"] >= 4 and row["negative"] == 0 else 1
            choice["support"].update(row["evidence"])
            choice["features"].add(feature)
    ranked = sorted(supported.items(), key=lambda item: (-item[1]["score"], item[0]))
    peak = ranked[0][1]["score"] if ranked else 0
    candidates = [{"sense": digest, "support": sorted(proof["support"]), "counterevidence": [],
                   "features": sorted(proof["features"]), "eligible": proof["score"] == peak,
                   "score": proof["score"], "origin": SCHEME} for digest, proof in ranked]
    eligible = [candidate for candidate in candidates if candidate["eligible"]]
    return candidates, eligible[0] if len(eligible) == 1 else None
