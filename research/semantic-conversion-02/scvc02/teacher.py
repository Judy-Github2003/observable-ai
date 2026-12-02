"""Executable Mandarin knowledge contracts. Codex, 2026-12-02 (SCVC02 continuation).

The declared senses and frames are teacher-authored. Surface aliases stay linked
to their contract; using an alias does not count as a separate authored sense.
Explicit relationships express type inclusion, never facts about input entities.
"""

from dataclasses import dataclass
from functools import lru_cache


TEACHER = "OA:SCV2:TEACHER:"
PROFILE = "zh-Hans-Mandarin-Modern"
VERSION = "2.0.0"

TYPE_PARENTS = {
    "entity": ("any",),
    "person": ("animate", "social"),
    "animal": ("animate",),
    "animate": ("entity",),
    "social": ("entity",),
    "organization": ("social",),
    "location": ("entity",),
    "venue": ("location", "thing"),
    "geography": ("location",),
    "building": ("venue",),
    "room": ("venue",),
    "accommodation": ("building",),
    "restaurant": ("building",),
    "thing": ("entity",),
    "artifact": ("thing",),
    "plant": ("thing",),
    "material": ("thing",),
    "food": ("thing",),
    "fruit": ("food", "plant"),
    "liquid": ("thing",),
    "drink": ("liquid", "food"),
    "liquid-food": ("liquid", "food"),
    "container": ("artifact",),
    "tool": ("artifact",),
    "device": ("tool",),
    "vehicle": ("artifact",),
    "furniture": ("artifact",),
    "clothing": ("artifact",),
    "document": ("artifact", "information"),
    "paper": ("artifact",),
    "book": ("document",),
    "ticket": ("document",),
    "message": ("information",),
    "abstract": ("entity",),
    "information": ("abstract",),
    "name": ("information",),
    "topic": ("abstract",),
    "financial": ("abstract",),
    "amount": ("financial", "quantity"),
    "medical": ("abstract",),
    "transport": ("abstract",),
    "language": ("information",),
    "work": ("abstract",),
    "property": ("abstract",),
    "number": ("quantity",),
    "quantity": ("abstract",),
    "proposition": ("any",),
    "event": ("proposition",),
    "time": ("any",),
    "duration": ("time",),
}


@lru_cache(maxsize=2048)
def is_a(actual, expected):
    """Check the declared type partial order without coercing unknown values."""
    if not actual or actual == "unknown":
        return False
    pending = [actual]
    visited = set()
    while pending:
        current = pending.pop()
        if current == expected or expected == "any":
            return True
        if current not in visited:
            visited.add(current)
            pending.extend(TYPE_PARENTS.get(current, ()))
    return False


@dataclass(frozen=True, slots=True)
class Lexeme:
    surface: str
    key: str
    category: str
    semantic_type: str
    evidence: tuple[str, ...] = ()
    value: object = None

    def matches(self, text, start=0):
        return text.startswith(self.surface, start)

    def specializes(self, semantic_type):
        return is_a(self.semantic_type, semantic_type)


@dataclass(frozen=True, slots=True)
class Role:
    name: str
    types: tuple[str, ...] = ()
    optional: bool = False

    def accepts(self, value):
        if value is None:
            return self.optional
        if not isinstance(value, dict):
            return False
        if value.get("kind") == "variable":
            expected = value.get("type")
            return not expected or not self.types or any(
                is_a(expected, semantic_type) or is_a(semantic_type, expected)
                for semantic_type in self.types
            )
        semantic_type = value.get("type")
        if value.get("kind") in {"operator", "event"}:
            semantic_type = "proposition" if value["kind"] == "operator" else "event"
        return not self.types or any(is_a(semantic_type, expected) for expected in self.types)


@dataclass(frozen=True, slots=True)
class Frame:
    key: str
    forms: tuple[str, ...]
    roles: tuple[Role, ...]
    evidence: tuple[str, ...] = ()
    effect: str | None = None

    def binding_issue(self, bindings):
        for name in bindings:
            if name not in {role.name for role in self.roles}:
                return f"undeclared_role:{name}"
        for role in self.roles:
            if not role.accepts(bindings.get(role.name)):
                reason = "missing_role" if bindings.get(role.name) is None else "role_type"
                return f"{reason}:{role.name}"
        return None


def _noun(surface, semantic_type, sense=None):
    identity = sense or surface
    return Lexeme(surface, f"OA:SCV2:LEX:{identity}", "N", semantic_type,
                  (f"{TEACHER}LEX:{identity}",))


def _function(surface, category, value, semantic_type="any"):
    identity = f"{category}:{value}"
    if category == "PRON" and value in {"speaker", "addressee"}:
        value = value.upper() + ("_GROUP" if surface.endswith("们") else "")
        semantic_type = "person"
    return Lexeme(surface, f"OA:SCV2:FUNC:{identity}", category, semantic_type,
                  (f"{TEACHER}FUNC:{identity}",), value)


# Calibrate types to valid selection in composed Mandarin. Similar objects that
# differ in role (phone as device vs phone call as information) retain two senses.
NOUNS_BY_TYPE = {
    "person": "老师 教师 学生 孩子 同事 经理 教授 医生 护士 病人 患者 司机 乘客 工人 店员 顾客 游客 作者 编辑 记者 研究员 主任 同学 朋友 父亲 母亲 爸爸 妈妈 姐姐 弟弟 哥哥 妹妹 客人 管理员 教练 农民 人 大家 村民 邻居 负责人",
    "animal": "猫 狗 鸟 鱼 马 羊 牛 猪 鹿 熊 海豚 君鹤 蜜蜂 小猫 小狗 鸽子 兔子 老虎 猴子",
    "organization": "公司 企业 集团 学校 大学 银行 政府 委员会 协会 基金会 研究所 医疗机构 机构 投资者 团队 俱乐部 法院 议会 委员会 工厂 媒体",
    "geography": "城市 村庄 山谷 河流 山坡 山顶 草原 森林 海边 机场 车站 港口 广场 公园 街道 路口 道路 北京 上海 南京 成都 苏州 杭州 广州 深圳 中国 香港 台湾",
    "room": "教室 办公室 厨房 客厅 会议室 卧室 实验室 病房 操场 仓库",
    "building": "图书馆 博物馆 医院 体育馆 剧院 商场 超市 书店 校园",
    "restaurant": "餐厅 饭店 餐馆 咖啡馆",
    "accommodation": "酒店 旅馆 宾馆 住所 民宿",
    "furniture": "桌子 桌 书桌 椅子 沙发 床 书架 架子 柜子 柜 梳妆台",
    "container": "盒 纸盒 木匣 木箱 盒子 箱 箱子 包 纸箱 水杯 杯子 盘子 书包 篮子 袋子 口袋 瓶 瓶子 碗 花瓶",
    "document": "文件 报告 申请 申请书 合同 表单 表格 照片 地图 通知 证书 邮件 信 信件 控制清单 清单 证明 文件夹 材料 报纸 日志 账单",
    "book": "书 书本 书籍 小说 词典 教材 笔记本 杂志 课本 传记 故事书 手册",
    "paper": "纸 卡片 便笺 卷轴 白纸 海报",
    "ticket": "票 车票 门票 机票 入场券 收据 发票",
    "artifact": "门 窗户 钥匙 球 礼物 包裹 照片墙 纸鹤 模型 雕像 手链 画 画框",
    "tool": "笔 钢笔 筷子 铅笔 刀 剪刀 勺子 尺子 雨伞 锤子 铲子 胶带",
    "device": "手机 电脑 电视 机器 设备 相机 电灯 灯 红绿灯 电梯 冰箱 风扇 电话",
    "vehicle": "公交车 汽车 单车 自行车 地铁 火车 飞机 轮船 车 卡车 出租车",
    "clothing": "衣服 鞋 围巾 帽子 手套 外套 衬衫 雨衣 校服",
    "plant": "树 柳树 花 草 玫瑰 菊花 兰花 树枝 叶子",
    "fruit": "苹果 香蕉 梨 橘子 橙子 桃子 葡萄 草莓 西瓜 柠檬 水果",
    "food": "面包 米饭 包子 饺子 火锅 蛋糕 饭 菜 牛肉 零食 馒头 面条",
    "liquid": "水 汁 油 雨水 溶液 海水 泥浆",
    "drink": "茶 咖啡 牛奶 果汁 饮料 可乐 酒 豆浆",
    "information": "名字 名称 地址 电话号码 号码 价格 信息 答案 意见 结果 问题 消息 解释 原因 位置 电话 规则 说明 新闻",
    "message": "短信 电报 口信",
    "medical": "症状 疾病 治疗 体检 疫苗",
    "financial": "股份 股票 债券 股权 利润 利息 收入 费用 资金 经费 贷款 营收 预算 证券",
    "amount": "钱 金额 款项 税款 付款 价款 租金",
    "transport": "路线 航线 车次 航班",
    "language": "中文 汉语 英语 法语 普通话 粤语",
    "topic": "科学 历史 电影 文学 文化 经济 金融 语法 语义 旅游 政策",
    "work": "课程 作业 项目 活动 任务 作业 考试 会议 计划 方案 实验",
    "property": "颜色 高度 温度 速度 长度 重量 深度 体积 宽度 成本",
    "thing": "东西 物品 石头 泥土 沙子 洁具 物体",
}

NAMES = ("小明", "小红", "小王", "小李", "小刘", "小陈", "小张", "小林", "小周", "小赵",
         "小雪", "小雨", "小青", "小华", "小丽", "小高", "小吴", "小孙", "小马", "阿明",
         "阿兰", "阿杰", "阿芳", "张三", "李四", "王五", "李雷", "韩梅梅")

# The value is the actual semantic effect of an attribute, connective or marker.
# The spelling of a function class is insufficient to infer which sense fired.
FUNCTIONS = {
    "PRON": {
        "我 我们": "speaker", "你 您 你们": "addressee", "他 她 他们 她们": "person_reference",
        "它 它们": "thing_reference", "自己": "reflexive",
    },
    "ADJ": {
        "红 红色": "red", "绿 绿色": "green", "蓝 蓝色": "blue", "白 白色": "white",
        "黑 黑色": "black", "黄 黄色": "yellow", "紫 紫色": "purple", "大": "large",
        "小": "small", "新": "new", "旧": "old", "好": "good", "坏": "bad",
        "重": "heavy", "轻": "light", "高": "tall", "矮": "short_stature", "长": "long",
        "短": "short_length", "远": "far", "近": "near", "贵": "expensive", "便宜": "cheap",
        "干净": "clean", "脏": "dirty", "漂亮": "pretty", "安静": "quiet", "热闹": "busy",
        "坚硬": "hard", "软 柔软": "soft", "冷 凉": "cold", "热 烫": "hot",
        "快 快速": "fast", "慢 缓慢": "slow", "成熟": "ripe", "透明": "transparent",
        "熟悉": "familiar", "陌生": "unfamiliar", "复杂": "complex", "简单": "simple",
    },
    "ADV": {
        "不": "negation", "没 没有 未 尚未": "not_actual",
        "也许 可能 或许 大概": "possible", "一定 肯定": "certain", "应该 应当": "ought",
        "必须 务必": "necessary", "禁止 不许 别 不要": "prohibit",
        "又": "repeated_actual", "再": "repeated_projected", "仍然 仍 还": "continuing",
        "正在 正 在": "progressive", "曾经 曾": "past_experience", "已经 已": "already",
        "即将 快要": "imminent", "刚刚 刚": "recent", "将要 将": "future",
        "慢慢": "slow_manner", "仔细": "careful_manner", "一起 一同": "jointly",
        "从来": "ever", "都 全都": "distributive", "只 仅仅 仅": "exclusive",
    },
    "WH": {
        "谁": "person", "什么": "entity", "哪里 哪儿": "location", "什么时候 何时": "time",
        "为什么 为何": "cause", "多少 几": "quantity", "怎么 如何": "manner",
        "是否": "polar",
    },
    "DET": {
        "这 这个": "proximal", "那 那个": "distal", "该": "previously_specified",
        "每 每个": "universal", "所有 全部": "all", "有些 一些": "existential",
        "任何": "free_choice", "没有任何": "none",
    },
    "MARK": {
        "把 将": "ba", "被": "bei", "让": "pivotal_cause", "由": "from_agent",
        "在": "at", "给": "recipient", "从 自": "origin", "向 往 到": "destination",
        "跟 同 和": "comitative", "用 借助": "instrument", "为 替": "beneficiary",
        "关于": "about", "比": "comparison", "的": "adnominal", "地": "adverbial",
        "得": "resultative_or_degree", "请": "polite_request", "吗 么": "polar_question",
        "吧": "mitigated_request", "呢": "topic_continuation",
    },
    "CONNECT": {
        "如果 若 假如 要是": "conditional", "就 那么": "consequence",
        "只有": "necessary_condition", "才": "necessity_consequence",
        "只要": "sufficient_condition", "否则": "negative_alternative",
        "因为 由于": "cause", "所以 因此 因而": "result",
        "虽然 尽管": "concession", "但是 但 可是 然而 却": "contrast",
        "而 且 而且 并且 和 与 及 以及": "conjunction",
        "或者 或": "disjunction", "要么": "exclusive_choice", "还是": "question_alternative",
        "先 首先": "first", "然后 再 随后 接着": "then",
        "同时": "simultaneous", "另外 此外": "addition", "也就是说 换句话说": "elaboration",
        "更正 准确地说 不对": "correction", "例如 比如": "example",
    },
    "ASPECT": {"了": "perfective", "过": "experiential", "着": "durative"},
    "TIME": {
        "今天 今日": "today", "昨天 昨日": "yesterday", "前天": "day_before_yesterday",
        "明天 明日": "tomorrow", "后天": "day_after_tomorrow", "现在 如今": "now",
        "早上 早晨": "morning", "上午": "before_noon", "中午": "noon", "下午": "afternoon",
        "晚上": "evening", "今年": "this_year", "去年": "last_year", "明年": "next_year",
    },
    "UNIT": {
        "米 公尺": "meter", "厘米 公分": "centimeter", "毫米": "millimeter", "千米 公里": "kilometer",
        "千克 公斤": "kilogram", "克": "gram", "升": "liter", "毫升": "milliliter",
        "分钟": "minute", "秒": "second", "小时": "hour", "天": "day", "周": "week",
        "个月": "month", "元": "yuan", "万元": "ten_thousand_yuan", "亿元": "hundred_million_yuan",
    },
    "CL": {
        "本": "book", "辆": "vehicle", "位 名": "person", "只": "animal", "杯 瓶": "liquid",
        "张": "paper", "份": "document", "间": "room", "棵": "plant", "个 件": "thing", "条": "long_or_flexible",
        "支 根": "elongated", "场": "event", "次 回": "event_frequency", "家": "organization_or_venue",
    },
    "REGION": {
        "里 内 里面": "inside", "外 外面": "outside", "上 上面": "above",
        "下 下面": "below", "前 前面": "front", "后 后面": "behind",
        "旁 旁边": "beside", "附近": "near", "之间": "between",
    },
}


def _lexical_contracts():
    for semantic_type, packed in NOUNS_BY_TYPE.items():
        for surface in dict.fromkeys(packed.split()):
            identity = f"{semantic_type}:{surface}"
            yield _noun(surface, semantic_type, identity)
    for surface in NAMES:
        yield Lexeme(surface, f"OA:SCV2:NAME:{surface}", "NAME", "person",
                     (f"{TEACHER}NAME:PERSON",), surface)
    function_types = {"ADJ": "property", "TIME": "time", "UNIT": "quantity", "PRON": "entity"}
    for category, groups in FUNCTIONS.items():
        for aliases, value in groups.items():
            for surface in aliases.split():
                yield _function(surface, category, value, function_types.get(category, "any"))
    for value, surface in enumerate("零一二三四五六七八九十"):
        yield _function(surface, "NUM", value, "number")
    yield _function("两", "NUM", 2, "number")


def _r(name, *types, optional=False):
    return Role(name, types, optional)


def _f(key, forms, *roles, effect=None):
    return Frame(key, tuple(forms.split()), tuple(roles), (f"{TEACHER}FRAME:{key}",), effect)


AGENT = _r("agent", "social")
MOVER = _r("agent", "animate", "vehicle")
LOCATION = _r("location", "location", "container", "furniture")
RECIPIENT = _r("recipient", "social")
EXPERIENCER = _r("experiencer", "animate", "social")
THEME = _r("theme", "entity")
OBJECT = _r("theme", "thing")
INFORMATION = _r("theme", "information")
OPTIONAL_LOCATION = _r("location", "location", "container", optional=True)
OPTIONAL_DEST = _r("destination", "location", optional=True)
OPTIONAL_SOURCE = _r("source", "entity", optional=True)

# A predicate owns the slot contract and, where licensed, an explicit state
# projection. For example reading and purchasing share neither role meaning nor
# effect, and lending never licenses a permanent ownership transition.
FRAMES = (
    _f("eat", "吃 食用", _r("agent", "animate"), _r("theme", "food", "plant")),
    _f("eat-up", "吃掉 吃完", _r("agent", "animate"), _r("theme", "food", "plant"), effect="consumed"),
    _f("drink", "喝 饮用", _r("agent", "animate"), _r("theme", "liquid")),
    _f("drink-up", "喝掉 喝完", _r("agent", "animate"), _r("theme", "liquid"), effect="consumed"),
    _f("cook", "烹饪 烧菜 烹调", AGENT, _r("theme", "food", optional=True)),
    _f("cut-food", "切 切开", AGENT, _r("theme", "food")),
    _f("cut-material", "剪 剪开 裁剪 剪断", AGENT, _r("theme", "paper", "clothing", "plant")),
    _f("pick-fruit", "摘 采摘", AGENT, _r("theme", "plant")),
    _f("wash", "洗 清洗 冲洗", AGENT, OBJECT),
    _f("wipe", "擦 擦拭", AGENT, OBJECT),
    _f("repair", "修 修理 修补", AGENT, _r("theme", "artifact", "building")),
    _f("destroy", "摧毁 销毁 毁掉", AGENT, _r("theme", "artifact", "building")),
    _f("break", "弄坏 砸坏 破坏", AGENT, OBJECT),
    _f("build", "建造 修建 兴建", AGENT, _r("theme", "building", "location", "artifact")),
    _f("manufacture", "生产 制造 制作", AGENT, _r("theme", "thing")),
    _f("install", "安装 装上", AGENT, _r("theme", "device", "artifact"), OPTIONAL_LOCATION),
    _f("place", "放 放在 放到 放进 搁在 摆在", AGENT, OBJECT, LOCATION, effect="place"),
    _f("remove", "拿走 搬走 取走 移走", AGENT, OBJECT, OPTIONAL_SOURCE, effect="remove-location"),
    _f("pick-up", "捡起 拾起 拾取", AGENT, OBJECT),
    _f("take", "拿 取 拿起 拿到 取出", AGENT, OBJECT, OPTIONAL_SOURCE),
    _f("carry", "搬 搬运 携带 提 挑 背着", AGENT, OBJECT, OPTIONAL_DEST),
    _f("push", "推 推动 挪", AGENT, OBJECT, OPTIONAL_DEST),
    _f("pull", "拉 拖 拉动 拖动", AGENT, OBJECT, OPTIONAL_DEST),
    _f("open-container", "开 打开 开启", AGENT, _r("theme", "container", "artifact")),
    _f("open-venue", "开 开设 开办", AGENT, _r("theme", "organization", "venue")),
    _f("close", "关 关闭 关上 关掉", AGENT, _r("theme", "artifact", "venue")),
    _f("hit-person", "打 击打 殴打", _r("agent", "person"), _r("theme", "person", "animal")),
    _f("hit-object", "打 敲 敲打", AGENT, _r("theme", "artifact")),
    _f("telephone", "打电话 致电", AGENT, _r("recipient", "social", optional=True)),
    _f("call", "呼叫 呼唤 叫喊", AGENT, _r("recipient", "animate", optional=True)),
    _f("see", "看 看见 看到 目睹", EXPERIENCER, _r("theme", "thing", "person", "animal", "location")),
    _f("hear", "听见 听到 聆听 听", EXPERIENCER, _r("theme", "information", "animate", "event")),
    _f("smell", "闻 闻到 嗅到", EXPERIENCER, _r("theme", "thing")),
    _f("touch", "摸 触摸 碰到", _r("agent", "animate"), _r("theme", "thing", "animate")),
    _f("watch-screen", "看 观看 收看", EXPERIENCER, _r("theme", "device", "topic", "event")),
    _f("read", "读 阅读 看 翻阅", _r("agent", "person"), _r("theme", "book", "document", "information")),
    _f("write", "写 撰写 写下", AGENT, _r("theme", "document", "information", "work")),
    _f("finish-writing", "写完 写好", AGENT, _r("theme", "document", "information", "work"), effect="written"),
    _f("draw", "画 绘制 描绘", AGENT, _r("theme", "thing", "location", "information")),
    _f("edit", "编辑 修订 修改 改写", AGENT, _r("theme", "document", "information")),
    _f("delete", "删除 删 删去", AGENT, _r("theme", "document", "information")),
    _f("print", "打印 印制", AGENT, _r("theme", "document", "information")),
    _f("copy", "复制 抄录 复印", AGENT, _r("theme", "document", "information", "thing")),
    _f("translate", "翻译 转译", AGENT, _r("theme", "document", "information"), _r("language", "language", optional=True)),
    _f("check", "查看 检查 核对 验证", AGENT, THEME),
    _f("search", "搜 寻找 查找 找 搜索", AGENT, THEME, OPTIONAL_LOCATION),
    _f("find", "找到 寻获", AGENT, THEME, OPTIONAL_LOCATION),
    _f("measure", "测量 测定", AGENT, _r("theme", "property", "quantity", "thing")),
    _f("count", "数 清点 统计", AGENT, _r("theme", "entity")),
    _f("calculate", "计算 核算 算出", AGENT, _r("theme", "quantity", "abstract")),
    _f("compare", "比较 对比 对照", AGENT, THEME, _r("standard", "entity", optional=True)),
    _f("record", "记录 登记 记下", AGENT, THEME),
    _f("approve", "批准 批复 核准", AGENT, _r("theme", "document", "work", "information")),
    _f("reject", "拒绝 驳回 否决", AGENT, _r("theme", "document", "information", "work", "proposition")),
    _f("complete", "完成 做完 结束", AGENT, _r("theme", "work", "event")),
    _f("start", "开始 启动 着手", AGENT, _r("theme", "work", "event", "device", optional=True)),
    _f("cancel", "取消 撤销 作废", AGENT, _r("theme", "work", "document", "event", "transport")),
    _f("reserve", "预订 订 预约 预定", AGENT, _r("theme", "accommodation", "restaurant", "room", "transport", "ticket", "event")),
    _f("book-buy", "订购", AGENT, _r("theme", "thing", "ticket")),
    _f("give", "给 给予 递给 交给 交付 递 交", AGENT, THEME, RECIPIENT, effect="transfer"),
    _f("gift", "送给 赠给 赠予 赠送 送", AGENT, THEME, RECIPIENT, effect="gift"),
    _f("lend", "借给 出借", AGENT, OBJECT, RECIPIENT, effect="lend"),
    _f("borrow", "借 借到 借用", AGENT, OBJECT, _r("source", "social", optional=True), effect="borrow"),
    _f("return-item", "还 还给 归还 退还", AGENT, OBJECT, _r("recipient", "social", optional=True), effect="return"),
    _f("deliver", "送到 送达 运送到 配送到", AGENT, OBJECT, _r("destination", "location"), effect="deliver"),
    _f("mail", "寄 寄给 邮寄 寄送", AGENT, _r("theme", "document", "artifact"), _r("recipient", "social", optional=True)),
    _f("send-message", "发 发送 发给 转发", AGENT, INFORMATION, _r("recipient", "social", optional=True)),
    _f("receive", "收 收到 接收 接到", RECIPIENT, THEME, _r("source", "social", optional=True)),
    _f("order", "订货 下单", AGENT, _r("theme", "thing", optional=True)),
    _f("buy", "买 购买 购入", AGENT, _r("theme", "thing", "financial", "ticket"), _r("source", "social", optional=True), effect="purchase"),
    _f("sell", "卖 出售 售出", AGENT, _r("theme", "thing", "financial"), _r("recipient", "social", optional=True), effect="sale"),
    _f("pay", "付 支付 付款 缴纳", AGENT, _r("theme", "amount", optional=True), _r("recipient", "social", optional=True)),
    _f("spend-money", "花 花费", AGENT, _r("theme", "amount", "duration")),
    _f("invest", "投资 注资", AGENT, _r("theme", "financial", "organization", "work", optional=True)),
    _f("pledge", "质押 出质", _r("pledgor", "social"), _r("pledged_asset", "financial"), _r("pledgee", "social", optional=True)),
    _f("freeze-assets", "冻结", _r("authority", "social"), _r("asset", "financial", "amount")),
    _f("lift-freeze", "解冻 解除冻结", _r("authority", "social"), _r("asset", "financial", "amount")),
    _f("buyback", "回购", _r("buyer", "organization"), _r("repurchased_asset", "financial"), _r("seller", "social", optional=True)),
    _f("increase-holding", "增持", AGENT, _r("holding", "financial")),
    _f("reduce-holding", "减持", AGENT, _r("holding", "financial")),
    _f("increase-level", "上升 上涨 增长 增加", _r("theme", "property", "quantity", "financial")),
    _f("decrease-level", "下降 下跌 减少 降低", _r("theme", "property", "quantity", "financial")),
    _f("move-go", "去 前往 走向", MOVER, _r("destination", "location")),
    _f("travel", "旅行 旅游", MOVER, OPTIONAL_DEST),
    _f("come", "来 过来", MOVER, OPTIONAL_DEST),
    _f("depart", "离开 出发 启程 走", MOVER, _r("source", "location", optional=True)),
    _f("arrive", "到 到达 抵达", MOVER, _r("destination", "location")),
    _f("enter", "进入 进 进去", MOVER, _r("destination", "location", optional=True)),
    _f("exit", "出去 出来 离开", MOVER, _r("source", "location", optional=True)),
    _f("return-travel", "回来 回去 返回 回", MOVER, OPTIONAL_DEST),
    _f("pass", "经过 路过 穿过 通过", MOVER, _r("route", "location")),
    _f("walk", "走路 步行 散步", _r("agent", "animate"), OPTIONAL_DEST),
    _f("run", "跑 跑步 奔跑", _r("agent", "animate"), OPTIONAL_DEST),
    _f("fly", "飞 飞行", _r("agent", "animal", "vehicle"), OPTIONAL_DEST),
    _f("drive", "驾驶 开 开车", AGENT, _r("theme", "vehicle", optional=True)),
    _f("ride", "骑 骑乘", _r("agent", "person"), _r("theme", "vehicle", "animal")),
    _f("sit", "坐 坐下", _r("agent", "animate"), OPTIONAL_LOCATION),
    _f("stand", "站 站立", _r("agent", "animate"), OPTIONAL_LOCATION),
    _f("lie", "躺 躺下", _r("agent", "animate"), OPTIONAL_LOCATION),
    _f("stay", "住 居住 住宿 留宿", _r("agent", "animate"), OPTIONAL_LOCATION),
    _f("sleep", "睡 休息 睡觉", _r("agent", "animate")),
    _f("wake", "醒 醒来 苏醒", _r("agent", "animate")),
    _f("dine", "吃饭 用餐 就餐", _r("agent", "animate"), OPTIONAL_LOCATION),
    _f("act", "做 执行", AGENT, _r("theme", "work", "event")),
    _f("work", "工作 上班", AGENT, OPTIONAL_LOCATION),
    _f("wait", "等 等待 等候", _r("agent", "animate"), _r("theme", "entity", optional=True)),
    _f("meet", "见面 会见 碰面 遇到 遇见", _r("agent", "animate"), _r("theme", "animate", "social", optional=True)),
    _f("help", "帮助 帮 协助", AGENT, _r("recipient", "animate", "social")),
    _f("teach", "教 教授 教会", AGENT, _r("theme", "information", "work", "language"), _r("recipient", "person", optional=True)),
    _f("learn", "学习 学会 学", AGENT, _r("theme", "information", "work", "language")),
    _f("try", "尝试 试", AGENT, _r("theme", "entity", "proposition")),
    _f("say", "说 讲 表示 声称", AGENT, _r("content", "information", "proposition")),
    _f("state", "说明 陈述 解释 叙述 描述", AGENT, _r("content", "information", "proposition")),
    _f("tell", "告诉 告知 通知", AGENT, _r("content", "information", "proposition"), RECIPIENT),
    _f("ask-content", "询问 咨询 打听 问", AGENT, _r("content", "information", "proposition"), _r("recipient", "social", optional=True)),
    _f("ask-person", "问", AGENT, _r("recipient", "social"), _r("content", "information", "proposition", optional=True)),
    _f("answer", "回答 答复 回复", AGENT, _r("content", "information", "proposition"), _r("recipient", "social", optional=True)),
    _f("request", "请求 要求 请", AGENT, _r("content", "proposition", "information"), _r("recipient", "social", optional=True)),
    _f("demand", "需要 索要", AGENT, _r("theme", "entity", "proposition")),
    _f("like", "喜欢 喜爱 钟爱", EXPERIENCER, _r("stimulus", "entity", "proposition")),
    _f("dislike", "讨厌 厌恶 反感", EXPERIENCER, _r("stimulus", "entity", "proposition")),
    _f("fear", "害怕 畏惧 恐惧", EXPERIENCER, _r("stimulus", "entity", "proposition")),
    _f("believe", "认为 觉得 相信", EXPERIENCER, _r("content", "proposition", "information")),
    _f("guess", "猜 猜测 怀疑", EXPERIENCER, _r("content", "proposition", "information")),
    _f("know", "知道 了解 知晓", EXPERIENCER, _r("content", "proposition", "information")),
    _f("discover", "发现 发觉 察觉", EXPERIENCER, _r("content", "proposition", "entity")),
    _f("forget", "忘记 忘 忘却", EXPERIENCER, _r("content", "proposition", "entity")),
    _f("remember", "记得 想起 记住", EXPERIENCER, _r("content", "proposition", "entity")),
    _f("want", "想 希望 盼望 想要", EXPERIENCER, _r("content", "proposition", "entity")),
    _f("plan", "打算 计划 准备", AGENT, _r("content", "proposition", "work")),
    _f("decide", "决定 选择", AGENT, _r("content", "proposition", "entity")),
    _f("possess", "有 拥有 持有", _r("holder", "social", "animate"), THEME, effect="possess"),
    _f("contain", "包含 装着 收纳", _r("container", "container", "organization", "thing"), THEME, effect="contains"),
    _f("own-by", "属于 归属", THEME, _r("holder", "social"), effect="belongs-to"),
    _f("located", "在 位于 坐落在", THEME, LOCATION, effect="located"),
    _f("is-a", "是 属于", THEME, _r("class", "entity")),
    _f("become", "成为 变成 变为", THEME, _r("result", "entity")),
    _f("connect", "连接 连通", _r("left", "thing", "location", "organization"), _r("right", "thing", "location", "organization")),
    _f("follow", "跟随 尾随 跟着", _r("follower", "animate", "vehicle"), _r("leader", "animate", "vehicle")),
)


LEXEMES = tuple(_lexical_contracts()) + tuple(
    Lexeme(form, frame.key, "V", "event", frame.evidence, frame.key)
    for frame in FRAMES for form in frame.forms
)

# Distinct concrete readings share the surface with inherited institutional or generic
# meanings. Admission still uses the role's type, for example a school as a venue.
NEW_NOMINAL_GROUPS = (
    ("venue", "学校 大学 医院 银行 厂区 车站 球场 课堂"),
    ("food", "咸菜 馒头 稀饭 米饭 鱼肉 豆腐 饺子 煎饼 鸡蛋 土豆 番茄 萝卜 快餐"),
    ("drink", "矿泉水 豆浆 米汤 咖啡 绿茶 红茶"),
    ("material", "冰 薄冰 冰块 蜡 金属 砂砾 玻璃 泥土"),
    ("document", "表格 收据 通知书 简报 电文 笔记 考卷 试卷 申请书 提案 操作手册 说明书"),
    ("information", "资料 数据 谜语 线索 日程 信号 指示 答案 声音"),
    ("container", "鱼缸 水壶 瓷碗 竹篮 保温杯 罐子 水盆 信封"),
    ("financial", "按揭 信贷 存款 借款 补贴 补偿 保费"),
    ("property", "湿度 压强 浓度 心情 密度 承重 距离 容量"),
    ("work", "功课 试验 调查 演习 巡检 补作业 值班"),
    ("room", "实验室 阅览室 接待室 储物间 走廊 门厅"),
    ("artifact", "绳索 望远镜 圆规 墙壁 试管 手电 书包 背包 纸箱"),
)
_known_senses = {(item.surface, item.semantic_type) for item in LEXEMES}
NEW_SENSES = tuple(_noun(word, typ, "scvc02-" + typ) for typ, words in NEW_NOMINAL_GROUPS
                   for word in words.split() if (word, typ) not in _known_senses)
NEW_FRAMES = (
    _f("wash-finish", "洗完 洗好", AGENT, _r("theme", "thing")),
    _f("dry", "晒干 晾干 烘干", _r("theme", "thing"), _r("cause", "animate", "thing", optional=True)),
    _f("pour", "倒进 倒入 注入 倾倒", AGENT, _r("theme", "liquid", "thing"),
       _r("destination", "location", "container", optional=True)),
    _f("cool", "冷却 降温 变凉", _r("theme", "thing", "property")),
    _f("melt", "融化 熔化 化开", _r("theme", "thing")),
    _f("freeze-material", "结冰 冻结 凝固", _r("theme", "thing", "liquid")),
    _f("rain", "下雨 降雨", _r("location", "location", optional=True)),
    _f("snow", "下雪 降雪", _r("location", "location", optional=True)),
    _f("approve-credit", "准许 批准 核准", _r("authority", "organization"), _r("theme", "financial")),
    _f("recite", "背诵 诵读 背", AGENT, _r("theme", "information", "document")),
    _f("hand-in", "上交 提交 递交", AGENT, _r("theme", "document", "work"),
       _r("recipient", "social", optional=True)),
    _f("verify", "核实 核验 查实", AGENT, _r("content", "information", "proposition", "document")),
    _f("suspect", "怀疑 疑心", _r("experiencer", "person"), _r("content", "proposition", "information")),
    _f("confirm-content", "确认 证实", _r("agent", "person", "organization"),
       _r("content", "proposition", "information")),
    _f("invite-to", "邀请 请", AGENT, _r("recipient", "person"), _r("content", "proposition")),
    _f("cause-action", "让 使 促使", AGENT, _r("recipient", "animate", "organization"), _r("content", "proposition")),
)
LEXEMES = (*LEXEMES, *NEW_SENSES)
FRAMES = (*FRAMES, *NEW_FRAMES)
FRAMES_BY_KEY = {frame.key: frame for frame in FRAMES}


def validate_teacher():
    """Reject conflicting IDs and undeclared types before release construction."""
    assert len(FRAMES_BY_KEY) == len(FRAMES), "duplicate_frame_key"
    for frame in FRAMES:
        assert frame.evidence and frame.forms and frame.roles, frame.key
        assert len(frame.forms) == len(set(frame.forms)), frame.key
        assert len(frame.roles) == len({role.name for role in frame.roles}), frame.key
        for role in frame.roles:
            assert all(is_a(semantic_type, "any") and semantic_type in TYPE_PARENTS
                       for semantic_type in role.types), (frame.key, role.name)
    for lexeme in LEXEMES:
        assert lexeme.surface and lexeme.key and lexeme.evidence, lexeme
        assert lexeme.semantic_type == "any" or lexeme.semantic_type in TYPE_PARENTS, lexeme

