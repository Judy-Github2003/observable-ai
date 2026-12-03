"""Codex, 2026-12-03. Rehydrate proven polarity for contracted property spellings."""

VERSION = "sse02.polarity.v1"

# These are scalar/property stems, reviewed at the morphological boundary.
# Lexicalized nouns such as 不锈钢 are outside this contract.
_TRANSPARENT_PROPERTIES = frozenset("""
稳定 安全 合理 准确 明确 清楚 可靠 完整 对称 平衡 平整 平坦 干净 整洁
正常 充分 公平 透明 一致 连贯 适当 方便 方便 明亮 健康 牢固 均匀
匹配 相同 连续 舒适 敏感 结实 合格 耐用 整齐 清晰 有效 灵活 方便
""".split())


def lexical_polarity(surface):
    if surface.startswith("不") and surface[1:] in _TRANSPARENT_PROPERTIES:
        return {"scope": "negated", "prefix": "不", "base_property": surface[1:], "contract": VERSION}
    return None


def polarity_senses(surface):
    if lexical_polarity(surface) is None:
        return ()
    return ({"pos": "ADJ", "native_pos": "ADJ", "source": "SSE02-REVIEWED-MORPHOLOGY",
             "type": "property", "semantic_type": "property", "frequency": 0,
             "sense_id": f"SSE02:POLARITY:{surface}", "evidence": (VERSION,), "confidence": "reviewed"},)
