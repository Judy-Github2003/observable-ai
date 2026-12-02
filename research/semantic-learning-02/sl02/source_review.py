"""Codex, 2026-12-02. Reviewed deferrals for frequent AS-SRL surface readings.

A deferment is a source-annotation decision. It never deletes an inherited
student frame. Each group identifies the extra discriminating evidence needed.
"""

REVIEW= {
 'scope-or-aspect-needs-overt-complement':(
   '可能 可 得 不得 有望 努力 尝试 应 须 会要 正在 曾 尚 须要 值得 争取 疑似 力求 尽量 尚可 未能 尚未 敢 能否 应否 必将'
 ),
 'nominal-or-gradable-needs-scale-and-boundary':(
   '大 高 多 好 新 少 重要 小 稳定 低 丰富 不同 一样 严格 明确 快 集中 明显 强 有限 强大 足够 广泛 严重 深入 巨大 顺利 活跃 大幅 充分 显著 优秀 适当 可靠 合理 较大 独立 正常'
 ),
 'movement-or-result-boundary-needs-role-evidence':(
   '上 出 入 起 起来 下 去 来 走 过 回 至 成 达 进入 出去 拿到 拿下 带 拿 放 出现 到 走出 走进 乘坐 爬 转 移 到过 进来 回来 越过 回归'
 ),
 'finite-verb-vs-function-word-needs-anchor-and-valency':(
   '对 当 非 系 得 见 发 开 打 判 加 花 换 占 处 等 经过 面对 承受 给 据 接 受 受到 备受 度 坐 曰 以 乃 就 即 系统性 之 称为 成为'
 ),
 'local-expression-needs-its-own-argument-sense':(
   '发挥 加大 突破 确保 放开 松绑 恢复 放松 集中 介入 拿下 判处 表现 展示 强化 增强 变化 缓解 升级 打造 上演 摄 涉嫌 整理 分类 广告 市场化 展开 融资 备案 封顶 放弃 扩建 授权 拟定'
 ),
 'possessor-theme-or-quantity-boundary-unresolved':(
   '具有 具备 加上 有所 缺乏 归 归于 研发 增发 中标 分配 过剩 '
 ),
 'topic-or-discourse-source-needs-attribution':(
   '显示 看来 相比 坦言 获悉 公开 传出 晒出 指 摘 要求 发现 报道 看到 知道 了解 感到 想 认为 觉得 发表 分享 认识 注意 重视 观测'
 ),
 'process-needs-distinct-subject-object-or-result-readings':(
   '关注 保持 迎来 死亡 产生 持续 达到 得到 获得 控制 维持 来自 处于 适用 提示 优化 调整 消除 确认 持有 转移 实行 满足 恢复 设计 有利于 提升 形成'
 ),
 'unlicensed-raw-effect-or-stronger-public-action-claim':(
   '入市 买卖 购房 上市 出让 投入 杀害 身亡 裁决 收养 破产 贷款 报警'
 ),
}
# Mapped forms are still reviewed at the reading level. The token-level ledger
# treats a mapped form with rejected traits as an unsupported scope, not as an
# altogether missing surface or a supervised negative.
from .source_specs import BY_FORM

EXCLUSIONS={}
for reason,words in REVIEW.items():
    for word in words.split():
        if word not in BY_FORM:
            EXCLUSIONS.setdefault(word,reason)
