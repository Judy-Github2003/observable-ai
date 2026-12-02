"""Codex, 2026-12-03. Explicit lexical views for token instances and sourced senses."""
from collections import Counter, OrderedDict
from hashlib import sha256
from pathlib import Path
import json
import re
import unicodedata


VERSION = "stcn.lexical.v2"
UPOS = frozenset(("ADJ", "ADP", "ADV", "AUX", "CCONJ", "DET", "INTJ", "NOUN", "NUM",
                  "PART", "PRON", "PROPN", "PUNCT", "SCONJ", "SYM", "VERB", "X"))
SC_POS = {"N":"NOUN", "PN":"PROPN", "NAME":"PROPN", "V":"VERB", "CL":"NOUN", "M":"NUM",
          "P":"ADP", "D":"ADV", "Q":"NOUN", "R":"PRON", "PRT":"PART", "C":"CCONJ",
          "LOC":"NOUN", "TIME":"NOUN", "UNIT":"NOUN", "REGION":"NOUN", "ASPECT":"PART"}
_NUMERIC = re.compile(r"(?:[0-9０-９]+(?:[.．][0-9０-９]+)?|[零〇一二两三四五六七八九十百千万亿兆]+(?:点[零〇一二三四五六七八九]+)?)")
_FUNCTION_WORDS = (
    ("PART", None, "的 地 得 了 着 过 吗 呢 吧 么 所 之"),
    ("ADP", None, "在 把 被 将 从 向 于 由 给 与 对 对于 按 按照 往 朝 到 比 为 为了 以 用 经 经过 关于 根据 随着"),
    ("PRON", None, "我 你 他 她 它 们 我们 你们 他们 她们 它们 谁 什么 哪 哪个 哪里 哪儿 那里 这里 其中 自己 彼此 相互"),
    ("DET", None, "这 那 每 各 某 该 本 另 另一 所有 任何 全部 每个 这个 那个 哪些 这些 那些"),
    ("CCONJ", None, "和 与 及 并 并且 而且 或 或者 以及 但 但是 不过 而"),
    ("SCONJ", None, "如果 假如 若 只要 除非 因为 由于 虽然 尽管 既然 所以 因此 那么 即使 直到"),
    ("ADV", None, "不 没 没有 未 未曾 尚未 曾经 已 已经 刚 刚刚 正 正在 仍 仍然 还 再 又 都 全 也 很 更 最 太 较 稍微 仅 只 随后 然后 接着 一直 一起 共同 可能 或许 也许 大概 据说 并未"),
    ("AUX", None, "会 能 能够 可以 应当 应该 必须 将 要 想 愿意 得 可能 是"),
    ("NOUN", "classifier", "个 本 张 只 匹 条 把 件 台 辆 杯 盘 批 所 家 盒 双 组 份 封 片 块 颗 名 位 棵 种 次 遍"),
    ("NOUN", "quantity", "元 米 公里 千米 厘米 毫米 克 千克 公斤 吨 升 分钟 秒 小时 岁 级 倍 点"),
    ("NOUN", "location", "上 下 里 内 外 前 后 左 右 中间 旁边 上方 下方 前面 后面 里面 外面 东边 西边 北面 南面"),
    ("NOUN", "time", "今天 昨天 昨日 明天 前天 后天 今早 上午 中午 下午 晚上 早晨 清晨 昨晚 周末 春天 夏天 秋天 冬天"),
    ("ADV", None, "先 首先 其次 同时 另外 此外 否则 因而 然而 却 才 就 何时 为什么 为何 怎么 如何 是否"),
    ("SCONJ", None, "要是 只有"),
    ("CCONJ", None, "可是 且 要么 还是"),
    ("PART", None, "请"),
    ("ADP", None, "自 跟 同 借助 替"),
    ("PRON", None, "何时 什么时候"),
    ("DET", None, "多少 几"),
)
# Compact, hand-authored standalone test vocabulary. Frozen live engine and SQLite
# extend this view; these grouped senses do not encode specific input sentences.
_CONTENT_WORDS = (
    ("VERB", "event", "有 没有 在 是 位于 存在 属于 包含 购买 买 购入 卖 销售 给 交给 赠送 送 归还 还 借 借用 收 收到 接收 拿 拿起 取出 取 放 放置 摆 摆放 放下 搬 搬到 搬运 递 递给 阅读 读 看 听 说 告诉 报告 认为 相信 发现 证实 确认 否认 解释 请求 允许 禁止 表示 发布 提供 提交 获得 取得 得到 准备 开始 结束 取消 到达 离开 进入 返回 回来 推 拉 打开 关闭 开 关 坐 站 走 跑 跑步 跳 游泳 吃 喝 写 正常 休息 发生 完成 损坏 修理 增加 减少 等于 达到 需要 出行 下雨"),
    ("ADJ", "property", "红 红色 蓝 蓝色 绿 绿色 黄 黄色 白 白色 黑 黑色 新 旧 大 小 高 低 长 短 快 慢 冷 热 重 轻 干净 安静 正确 完整 合法 清晰 明确 漂亮 好 亮 暗 开着 闭合 免费 简单 可见 可用 重要 忙 满 空"),
    ("NOUN", "fruit", "苹果 梨 香蕉 桃 李子 橙子 柚子 西瓜 葡萄 草莓 樱桃 水果"),
    ("NOUN", "person", "人 学生 老师 教师 店员 经理 职员 员工 孩子 爸爸 妈妈 爷爷 奶奶 叔叔 阿姨 记者 医生 护士 工人 同学 朋友 客人 读者 作者 研究员 邻居 司机 消防员 代表 居民 救援人员"),
    ("NOUN", "organization", "学校 公司 银行 委员会 研究所 研究院 基金会 机构 团队 单位 政府 报社 商店 车站 医院 商场"),
    ("NOUN", "location", "教室 房间 办公室 公园 操场 院子 门口 超市 图书馆 实验室 仓库 市场 餐厅 地面 北京 上海 深圳 中国 天台 操场"),
    ("NOUN", "artifact", "桌子 椅子 书包 房门 抽屉 门 窗 钥匙 设备 机器 手机 电脑 电视 地图 钢笔 书架 自行车 杯子 篮子 铅笔 裤子 衣服 水壶 灯 球 玩具 汽车 卡车 盒子 箱子 背包 雨伞 通行证 车票"),
    ("NOUN", "document", "书 报纸 文件 图册 记录 报告 文件夹 说明书 通知 表格 文档 名单 文章 日记 教材 资料"),
    ("NOUN", "thing", "石头 沙子 雨 雨水 叶子 玻璃 木材 水泥 塑料 纸 金属 土地 河流 山峰"),
    ("NOUN", "food", "米饭 面包 面条 饺子 鸡蛋 番茄 土豆 菜 糖 蛋糕 饼干 白菜"),
    ("NOUN", "event", "活动 会议 出行 比赛 检查 试验 课程 考试 访问 展览 手术 交易 火灾"),
)
_PERSON_PREFIX = frozenset("小老阿")
_NAME_BLOCK = frozenset("的地得了着过是有没不何谁那这这么些哪在将被把给和与应会能人们吗呢")
_SURNAME_GLYPHS = frozenset("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于傅皮卞齐康伍余元顾孟平黄熊叶万石徐郭高林刘梁谢周陆许邓胡宋钟夏白崔丁杜田")
_PROPER_SUFFIX = {"大学":"organization", "学院":"organization", "公司":"organization",
                  "研究院":"organization", "委员会":"organization", "基金会":"organization",
                  "市":"location", "区":"location", "路":"location", "公园":"location"}


def normalize_pos(pos):
    if pos in UPOS:
        return pos
    return SC_POS.get(pos, "X")


def _id(namespace, *parts):
    return namespace + ":" + sha256(json.dumps(parts, ensure_ascii=False).encode("utf8")).hexdigest()[:24]


def _sense(form, pos, source, native_pos, typ=None, *, frequency=0, identity=None,
           evidence=(), confidence="source"):
    return {"pos":normalize_pos(pos), "type":typ, "semantic_type":typ, "source":source, "native_pos":native_pos,
            "frequency":frequency, "sense_id":identity or _id(source, form,pos,typ,native_pos),
            "evidence":tuple(evidence), "confidence":confidence}


def _seed():
    entries = {}
    for pos, typ, group in (*_FUNCTION_WORDS, *_CONTENT_WORDS):
        for form in group.split():
            native = "CL" if typ == "classifier" else pos
            entries.setdefault(form, []).append(_sense(form,pos,"STCN01-REVIEWED",native,typ,
                                          evidence=(VERSION,), confidence="reviewed"))
    return entries


def _chinese(text):
    return all("\u3400" <= ch <= "\u9fff" for ch in text)


def _native_category(lexeme):
    if lexeme.key.startswith("OA:SCV2:SENSE:COW-1.1:"):
        return "COW-1.1"
    if lexeme.key.startswith("OA:SC02:") or lexeme.key.startswith("OA:SCV2:"):
        return "HOWNET-OPEN"
    return "E3-FROZEN"


def _convert(form, lexeme, is_local=False):
    category = lexeme.category
    source = "E3-FROZEN" if is_local else _native_category(lexeme)
    typ = "classifier" if category == "CL" else None if lexeme.semantic_type == "any" else lexeme.semantic_type
    return _sense(form, category, source, category, typ, identity=lexeme.key,
                  evidence=lexeme.evidence, confidence="source")


class Lexicon:
    """Read-only view over live E3 lexical contracts, optional train-only POS observations."""

    def __init__(self, overlay=None, parent=None, ud_index=None, *, engine=None, max_senses=20,
                 disable=()):
        if not 1 <= max_senses <= 100:
            raise ValueError("invalid lexical ambiguity cap")
        if engine is not None and (overlay is not None or parent is not None):
            raise ValueError("supply either an existing E3 engine or source paths")
        self._seed = _seed()
        self.engine = engine
        self.sources = getattr(engine, "sources", None)
        self._owned = False
        self.max_senses = max_senses
        self.disabled = frozenset(disable)
        self._cache = OrderedDict()
        self._stats = Counter()
        self._ud = {}
        self._ud_source = None
        if overlay is not None or parent is not None:
            from scvc02.sources import SourceContracts
            self.sources = SourceContracts(parent, overlay=overlay, disabled=tuple(self.disabled))
            self._owned = True
        if ud_index is not None:
            obj = json.loads(Path(ud_index).read_text(encoding="utf8"))
            if obj.get("schema") != "stcn.ud-lex.v1" or obj.get("split") != "train":
                raise ValueError("expected a train-only STCN UD lexical sidecar")
            self._ud = obj["forms"]
            self._ud_source = obj["sha256"]

    def close(self):
        if self._owned:
            self.sources.close()
            self._owned = False
        self._cache.clear()

    def __enter__(self):
        return self

    def __exit__(self, typ, value, traceback):
        self.close()

    @property
    def statistics(self):
        return dict(self._stats)

    def _remember(self, form, rows):
        self._cache[form] = tuple(rows)
        self._cache.move_to_end(form)
        if len(self._cache) > 28000:
            self._cache.popitem(last=False)

    def prefetch(self, surfaces):
        """Use the actual owning SELECT contract to batch unknown lookup keys."""
        if self.sources is None:
            return
        work = sorted({form for form in surfaces if form and form not in self._cache})
        if not work:
            return
        rows = self.sources.lexemes_many(work)
        self._stats["source_batch_calls"] += 1
        self._stats["source_keys_examined"] += len(work)
        for form in work:
            candidates = rows.get(form, ())
            self._stats["source_senses_read"] += len(candidates)
            self._remember(form, candidates)

    def _grounded(self, form):
        if self.sources is not None and form not in self._cache:
            self.prefetch((form,))
        source = self._cache.get(form, ())
        if form in self._cache:
            self._cache.move_to_end(form)
        result = []
        if "STCN01-REVIEWED" not in self.disabled:
            result.extend(self._seed.get(form, ()))
        if self.engine is not None and "E3-FROZEN" not in self.disabled:
            local = self.engine.lexicon.get(form, ())
            for item in local:
                derived = _convert(form,item,True)
                if item.category in {"MARK","CONNECT","WH"}:
                    hints = {x["pos"] for x in self._seed.get(form,())
                             if x["pos"] in {"ADP","ADV","AUX","CCONJ","DET","PART","PRON","SCONJ"}}
                    if hints:
                        result.extend(derived | {"pos":pos,"pos_mapping":VERSION} for pos in sorted(hints))
                    else:
                        result.append(derived | {"confidence":"unmapped_native_class"})
                else:
                    result.append(derived)
            if getattr(self.engine, "frames", {}).get(form):
                for frame in self.engine.frames[form]:
                    result.append(_sense(form,"VERB","E3-FROZEN","V","event",
                                         identity="frame:"+frame.key, evidence=frame.evidence))
        result.extend(converted for row in source if (converted := _convert(form,row))["source"] not in self.disabled)
        if "UD-GSDSIMP" not in self.disabled:
            for pos, xpos, freq in self._ud.get(form, ()):
                result.append(_sense(form,pos,"UD-GSDSIMP",xpos,frequency=freq,
                                     evidence=("train-sha256:" + self._ud_source,)))
        return result

    def lookup(self, surface):
        """Keep native hypotheses and POS distinct from possible semantic classes."""
        if not isinstance(surface,str) or not surface:
            return ()
        form = unicodedata.normalize("NFC",surface)
        result = self._grounded(form)
        if all(unicodedata.category(ch).startswith("P") for ch in form):
            result.append(_sense(form,"PUNCT","UNICODE", "P*",evidence=(VERSION,)))
        if _NUMERIC.fullmatch(form):
            result.append(_sense(form,"NUM","STCN01-CHARACTER","numeric","number",
                                 evidence=("stcn.numeric.syntax.v1",),confidence="licensed"))
        if not result and _chinese(form) and "STCN01-SHAPE" not in self.disabled:
            # Shape-only proposals remain low-certainty and do not authorize
            # world facts. A noun type requires independent role validation.
            name = (len(form) in {2, 3} and form[0] in _PERSON_PREFIX and form[1] in _SURNAME_GLYPHS and
                    not any(ch in _NAME_BLOCK for ch in form[1:]))
            suffix = next((item for item in _PROPER_SUFFIX if 2 < len(form) <= 8 and form.endswith(item)
                           and len(form) > len(item) and not any(ch in _NAME_BLOCK for ch in form)), None)
            if name or suffix:
                result.append(_sense(form,"PROPN","STCN01-SHAPE","unknown-proper",
                                     "person" if name else _PROPER_SUFFIX[suffix],
                                     evidence=("stcn.proper.shape.v1",),confidence="provisional"))
        self._stats["lookup_calls"] += 1
        if not result:
            self._stats["unsupported_forms"] += 1
            return ()
        # Preserve per-POS alternatives before a same-class polysemy can fill the cap.
        unique = tuple({(item["sense_id"],item["pos"]):item for item in result}.values())
        best, rest, seen = [], [], set()
        ranked = sorted(unique,key=_sense_order)
        for sense in ranked:
            pos = sense["pos"]
            if pos in seen:
                rest.append(sense)
            else:
                seen.add(pos)
                best.append(sense)
        if len(unique) > self.max_senses:
            self._stats["senses_pruned"] += len(unique)-self.max_senses
        return tuple((best+rest)[:self.max_senses])

    def annotate(self, tokens, forced_pos=False):
        """Consume supplied boundaries exactly. C/D overrides only the POS hypothesis."""
        self.prefetch(tuple(item["text"] for item in tokens))
        return [self.annotated(item, self.lookup(item["text"]), forced_pos) for item in tokens]

    def annotated(self, item, senses, forced_pos=False):
        token = dict(item)
        given = token.pop("pos",None)
        if forced_pos and given:
            pos = normalize_pos(given)
            token["pos"] = pos
            senses = tuple(sense for sense in senses if sense["pos"]==pos)
            if not senses:
                senses = (_sense(item["text"],pos,"STCN01-TEACHER-POS",given,
                                 evidence=("teacher-pos-only",),confidence="teacher-conditioned"),)
        if not senses:
            senses = (_sense(item["text"],"X","STCN01-UNKNOWN","unknown",confidence="unknown"),)
        token["senses"] = [dict(sense) for sense in senses]
        token["best_pos"] = senses[0]["pos"]
        return token


_SOURCE_PRIORITY = {"UNICODE":0,"STCN01-CHARACTER":1,"STCN01-REVIEWED":2,"E3-FROZEN":3,
                    "UD-GSDSIMP":4,"COW-1.1":5,"HOWNET-OPEN":6,"STCN01-SHAPE":7}


def _sense_order(sense):
    return (_SOURCE_PRIORITY.get(sense["source"],8), -sense["frequency"], sense["sense_id"])
