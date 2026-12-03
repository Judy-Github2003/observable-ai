"""Codex, 2026-12-03. SSE-01 Mandarin constituent and lexical valency contracts."""
from dataclasses import dataclass
from typing import NamedTuple


VERSION = "sse01.syntax.v1"
SOURCE = "STCN01 grammar category ancestry and SSE-01 reviewed overt-constituent policy"


class Frame(NamedTuple):
    family: str
    required: tuple[str, ...]
    source: str


FRAMES = {}


def valencies(family, required, forms):
    for form in forms.split():
        FRAMES.setdefault(form, []).append(Frame(family, required, SOURCE))


valencies("intransitive", (), """
    睡觉 睡醒 休息 跑步 走路 散步 游泳 到达 回来 返回 离开 出发 起飞 降落
    倒塌 掉落 坠落 升起 下降 上升 开花 发芽 落叶 消失 出现 摇晃 哭 笑
    爆裂 破裂 结冰 融化 停止 开始 结束 迟到 获胜 咳嗽 点头 站立 奔跑
    燃烧 蒸发 沉没 停留 下车 上车 退场 起床 转身 出门 进门 漂浮 打喷嚏
    跑 走 跳 坐 站 下雨 下雪 发生 熄灭 停电 苏醒 坍塌 移动 流动 退潮 涨潮
    到 来 进 回 去 亮 灭 坏 损坏 关闭 断裂 脱落 破损 转动 振动 犹豫 爬行 敲门 唱歌
    劳动 歇息 等待 训练 学习 做饭 煮粥 营业 打扫 开会 玩耍 飞走 值班 睡 停驶 集合
    竞赛 闲聊 谈话 呼吸 哺乳 打滚 奋斗 弹跳 跳跃 工作 交谈 照顾 等候 堵塞 摆动 卧倒
""")
valencies("transitive", ("object",), """
    购买 买 购入 卖 销售 选购 订购 预订 吃 喝 阅读 读 写 看 听 看见 听见
    推 拉 搬 搬运 移动 触摸 清洗 擦拭 擦 洗 切 打 砸 敲 击打 殴打 暴打 猛击
    打开 合上 关上 开启 捡起 捡 拿 拿起 拿出 取 取出 收到 接收 收取 收集 收拾
    领取 取得 获得 得到 保存 保管 整理 修理 修复 检查 审核 审阅 查阅 查看
    提交 发布 公布 印刷 记录 观察 测量 称量 比较 统计 计算 测试 校验 验证 完成
    归还 还 借 借用 借出 寄 递 传递 交 送 赠送 给 交给 递给 欢迎 帮助 引导
    关闭 盖 折 摘 采摘 捕捉 抓 装载 卸载 搭建 建造 拆除 锁 锁上 拔 关闭
    保护 运输 培养 绘制 画 修剪 备份 复制 打印 取消 准备 参加 安装 拆开 修建
    清理 更换 核对 回收 收购 采集 烹调 煮 烘烤 喂 饮用 品尝 选择 拒绝 接受 确认
    批准 签署 编写 翻阅 翻译 描写 解释 学习 研究 制作 冲洗 装订 收回 撕开 剪 刷
    装 填写 登记 加热 冷藏 抛 扔 收 打捞 发现 寻找 追赶 支持 拜访 联系 抓住
    装卸 搬动 盘点 烧制 批改 描绘 补充 捡拾 捕捞 介绍 栽种 收藏 蒸熟 打磨 熨烫 搬走
    穿 采摘 剪断 敲响 削尖 采访 赠予 种 爱 喜欢 训练 投递 分发 归档
    发放 演奏 改造 描摹 刨平 检索 扫描 照亮 替换 裁剪 复印 粉刷 密封 绘画
""")
valencies("transfer", ("recipient", "object"), "给 送 赠送 递 递给 交 交给 归还 还 借 借给 教 告诉 赔 偿还 还给 分给 送给 卖给 赠予 递送 转交 赠与")
valencies("copula", ("object",), "是 就是 不是")
valencies("existential", ("object",), "有 没有 存在 出现")
valencies("locative", ("location",), "在 位于 坐落于")
valencies("possessive", ("object",), "有 没有 拥有 持有 属于 归属 包含")
valencies("placement", ("object", "location"), "放 放置 摆放 摆 搁 搁置 安放 放在 插在 置于 贴在")
valencies("report", ("content",), "说 表示 报告 解释 确认 相信 认为 否认 提醒 宣称")
valencies("report-recipient", ("recipient", "content"), "告诉 回答 告知")
valencies("inquiry", ("recipient", "content"), "询问")
# Stable order makes a repeated spelling in a single family harmless.
FRAMES = {form: tuple(dict.fromkeys(rows)) for form, rows in FRAMES.items()}

RESIDUAL_WORDS = {
    "打": ("困境", "针", "电话", "雨伞", "球", "车", "伞", "折", "包", "结"),
}
LOCATIVE_PREFIX = frozenset(("在", "于", "到", "往", "向"))
QUOTE_PAIRS = {"“": "”", "‘": "’", "「": "」", "『": "』", '"': '"'}


@dataclass(frozen=True)
class Rule:
    key: str
    lhs: str
    rhs: tuple[str, ...]
    head: int
    bindings: tuple[str, ...]
    kind: str
    operation: str
    positive: str
    negative: str
    quality: float = 0.0


def rule(key, lhs, rhs, head, bind, kind, operation, positive, negative, quality=0.0):
    return Rule(key, lhs, tuple(rhs.split()), head, tuple(bind.split()), kind, operation, positive, negative, quality)


RULES = (
    rule("nominal", "NP", "N", 0, "head", "NP", "identity", "苹果", "仅的"),
    rule("interrogative-nominal", "NP", "WH", 0, "head", "NP", "wh", "谁", "吗"),
    rule("verbal", "V", "VERB", 0, "head", "PRED", "verbal", "买", "没有未知谓词许可"),
    rule("attribute", "V", "ADJ", 0, "head", "PRED", "attribute", "门宽", "单独宽缺被陈述对象"),
    rule("number-classifier", "QP", "NUM CLF", 0, "number classifier", "MOD", "quantity", "两本", "本两"),
    rule("adjective-marked", "APD", "ADJ DE", 0, "head marker", "MOD", "identity", "干净的", "干净地"),
    rule("degree-attribute", "APD", "ADV APD", 1, "degree head", "MOD", "identity", "很干净的", "程度没有性质"),
    rule("unknown-ownership", "UNKFIELD", "OWNFIELD UNKNOWNAD", 1, "field head", "MOD", "identity", "归属未知的家", "归属已知不可作未知标签"),
    rule("explicit-unknown-marker", "APD", "UNKFIELD DE", 0, "head marker", "MOD", "identity", "归属未知的", "缺未知所属字段"),
    rule("adjective-bare", "NP", "ADJ NP", 1, "modifier head", "NP", "modify", "红苹果", "苹果红无同一名词短语", -.10),
    rule("adjective-modified", "NP", "APD NP", 1, "modifier head", "NP", "modify", "干净的杯子", "干净的没有中心"),
    rule("quantified", "NP", "QP NP", 1, "quantity head", "NP", "modify", "两本旧书", "两本没有中心"),
    rule("det-np", "NP", "DET NP", 1, "determiner head", "NP", "modify", "这本教材", "这的教材"),
    rule("det-classifier", "DET", "DET CLF", 0, "head classifier", "MOD", "identity", "这本", "本这"),
    rule("owner-marker", "OWNER", "NP DE", 0, "head marker", "MOD", "identity", "老师的", "的老师"),
    rule("owned", "NP", "OWNER NP", 1, "owner head", "NP", "modify", "老师的钢笔", "老师钢笔无领属标记", .16),
    rule("localizer", "NP", "NP LOC", 0, "head location", "NP", "modify", "桌子上", "上没有处所参照"),
    rule("np-coord-left", "NPC", "NP JOIN", 0, "head marker", "MOD", "identity", "苹果和", "和苹果"),
    rule("np-coord", "NP", "NPC NP", 0, "left right", "NP", "nominal-coordinate", "苹果和青菜", "苹果和缺右项"),
    rule("location-marker", "PP", "PREP NP", 1, "marker head", "PP", "prep", "向小张", "向无对象"),
    rule("prep-aspect", "PREP", "PREP ASP", 0, "head aspect", "MOD", "prep-aspect", "放置在了木架上", "向了目标"),
    rule("predicate-aspect", "V", "V ASP", 0, "head aspect", "PRED", "pred-aspect", "购买了", "了购买"),
    rule("predicate-negation", "V", "NEG V", 1, "negation head", "PRED", "prefix", "没买", "买没"),
    rule("predicate-modal", "V", "MODAL V", 1, "modality head", "PRED", "prefix", "想买", "买想"),
    rule("predicate-adverb", "V", "ADV V", 1, "adverb head", "PRED", "prefix", "昨天买", "买昨天"),
    rule("predicate-time", "V", "TIME V", 1, "adverb head", "PRED", "prefix", "昨天买", "买昨天", .07),
    rule("manner-marked", "ADV", "ADJ DEADV", 0, "head marker", "MOD", "identity", "缓慢地", "缓慢的"),
    rule("manner-adverb-marked", "ADV", "ADV DEADV", 0, "head marker", "MOD", "identity", "狠狠地", "狠狠的"),
    rule("predicate-location", "V", "V PP", 0, "head location", "PRED", "attach-location", "放置在架上", "向牢靠动词缺地点", .15),
    rule("predicate-before-location", "V", "PP V", 1, "oblique head", "PRED", "attach-before", "向老师询问", "询问向老师"),
    rule("predicate-complement", "V", "V RES", 0, "head complement", "PRED", "complement", "打碎", "碎替宾语"),
    rule("object", "VP", "V NP", 0, "predicate object", "VP", "object", "买苹果", "睡觉苹果", .08),
    rule("transfer-prefix", "VREC", "V NP", 0, "predicate recipient", "VP", "transfer-prefix", "递给老师", "睡觉老师"),
    rule("transfer-object", "VP", "VREC NP", 0, "head object", "VP", "transfer-object", "递给老师书", "交给老师缺物", .17),
    rule("post-object-location", "VP", "VP PP", 0, "head location", "VP", "attach-location", "放苹果在桌上", "买苹果向桌上"),
    rule("bare-sv", "CLAUSE", "NP V", 1, "subject predicate", "CLAUSE", "clause", "学生睡觉", "学生购买了"),
    rule("nominal-vp", "CLAUSE", "NP VP", 1, "subject phrase", "CLAUSE", "clause", "我吃苹果", "睡觉苹果"),
    rule("ba-prefix", "BA_NP", "BA NP", 1, "marker theme", "MOD", "identity", "把文件", "把缺对象"),
    rule("ba-vp", "PASSVP", "BA_NP V", 1, "front predicate", "VP", "ba", "把文件放在桌上", "把文件睡觉"),
    rule("bei-prefix", "BEI_NP", "BEI NP", 1, "marker agent", "MOD", "identity", "被小李", "被缺施事"),
    rule("bei-vp", "PASSVP", "BEI_NP V", 1, "front predicate", "VP", "bei", "被小李打了", "被老师睡觉"),
    rule("marked-clause", "CLAUSE", "NP PASSVP", 1, "subject phrase", "CLAUSE", "clause", "苹果被小明吃了", "苹果被吃无施事", .25),
    rule("relative-gap", "GAP", "NP V", 1, "subject predicate", "CLAUSE", "gap", "老师购买的书", "老师睡觉的书不能填动作对象"),
    rule("relative-marker", "REL", "GAP DE", 0, "head marker", "MOD", "identity", "老师买的", "老师买地"),
    rule("relative-np", "NP", "REL NP", 1, "relative head", "NP", "modify", "老师买的三本书", "老师买的缺共享中心", .2),
    rule("interrogative", "CLAUSE", "CLAUSE Q", 0, "head marker", "CLAUSE", "question", "苹果熟了吗", "苹果吗无谓词"),
    rule("sentence-ending", "DOC", "CLAUSE END", 0, "head punctuation", "CLAUSE", "sentence-end", "我买苹果。", "苹果。"),
    rule("nested-ending", "DOC", "DOC END", 0, "head punctuation", "CLAUSE", "sentence-end", "我买苹果。", "重复多个句尾", -.2),
    rule("condition-prefix", "CONDS", "IF CLAUSE", 1, "marker antecedent", "MOD", "identity", "如果他走", "如果他没有谓词"),
    rule("condition-comma", "CONDSEP", "CONDS COMMA", 0, "head punctuation", "MOD", "identity", "如果他走，", "缺后件"),
    rule("condition-then", "CONDSEP", "CONDSEP THEN", 0, "head marker", "MOD", "identity", "如果他走，那么", "重复那么", -.07),
    rule("condition-unpunctuated", "CONDSEP", "CONDS THEN", 0, "head marker", "MOD", "identity", "如果他走那么", "缺后件"),
    rule("conditional", "CLAUSE", "CONDSEP CLAUSE", 1, "front consequent", "CONDITION", "condition", "如果我买桂花，那么小李会收到桂花", "只有前件", .30),
    rule("clause-join", "JOINS", "CLAUSE JOIN", 0, "left marker", "MOD", "identity", "学生来了但是", "只有连接词"),
    rule("clause-comma", "JOINS", "CLAUSE COMMA", 0, "left punctuation", "MOD", "identity", "学生来了，", "缺右分句"),
    rule("clause-bridge", "JOINS", "JOINS JOIN", 0, "head marker", "MOD", "identity", "学生来了，但是", "重复连接词"),
    rule("coordination", "CLAUSE", "JOINS CLAUSE", 0, "front right", "COORD", "coordinate", "他读书，我写字", "后句残缺", -.12),
    rule("document", "DOC", "DOC DOC", 0, "left right", "COORD", "identity", "他读书。我写字。", "残句不是文档"),
    rule("document-tail", "DOC", "DOC CLAUSE", 0, "left right", "COORD", "identity", "他读书。我写字", "尾句仅名词"),
    rule("quote-left", "QUOTEL", "LQUOTE CLAUSE", 1, "marker content", "MOD", "identity", "“他看书", "残句"),
    rule("quote-left-doc", "QUOTEL", "LQUOTE DOC", 1, "marker content", "MOD", "identity", "“他看书。", "残句"),
    rule("quote-object", "QUOTED", "QUOTEL RQUOTE", 0, "front close", "QUOTE", "quote", "“他看书。”", "左右引号不配对"),
    rule("report-prefix", "REPORT", "NP V", 1, "subject predicate", "CLAUSE", "report-gap", "老师说", "老师说缺后接内容"),
    rule("report-recipient", "REPORT", "NP VREC", 1, "subject phrase", "CLAUSE", "report-gap", "小张回答小王", "小张回答缺内容"),
    rule("report-colon", "REPORTC", "REPORT COLON", 0, "head punctuation", "MOD", "identity", "老师说：", "缺引语"),
    rule("report-comma", "REPORTC", "REPORT COMMA", 0, "head punctuation", "MOD", "identity", "老师说，", "缺引语"),
    rule("direct-report", "CLAUSE", "REPORTC QUOTED", 0, "report content", "QUOTE", "report", "老师说：“我看书。”", "喂：“我看书。”"),
    rule("indirect-report", "CLAUSE", "REPORTC CLAUSE", 0, "report content", "QUOTE", "report", "小张回答小王，小李在家", "无正当报告谓词"),
    rule("no-punct-report", "CLAUSE", "REPORT CLAUSE", 0, "report content", "QUOTE", "report", "小王向小张询问小李在哪里", "报告内容缺谓语"),
)
