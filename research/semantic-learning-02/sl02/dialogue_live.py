"""Codex, 2026-12-02. SL02 lexical, spatial and revision contracts at session boundary."""
from dataclasses import dataclass, replace
from functools import partial
import json

from .commitment import (Authority, Pending, affected, blocks, repair_offset,
                         scope_authority, strip_cues, REFERENCE_TAILS, DOUBLE_DENIAL)


PREFIX = "OA:SL02:DIALOGUE:"
DIALOGUE_BUDGET = 128
VOICE_CAP = 8
STATE = ("存放在", "放置在", "坐落在", "保存在", "安置在", "安置于", "存于",
         "位于", "搁在", "留在", "停在", "摆在", "放在", "在")
MOVEMENT = ("搬到了", "拿到了", "挪到了", "移动到", "移到了", "转移到",
            "收进去", "收入了", "放进了", "装进了", "放入了", "搬到", "拿到", "挪到",
            "移到", "移至", "收进", "收入", "放进", "放入", "装进", "装入", "搁进",
            "藏进", "放到", "收到")
STATE_CUES = (*REFERENCE_TAILS, "此刻", "眼下", "如今", "就", "可", "单独", "正", "现", "原本")
STATIVE_PLACEMENT = ("存放在", "放置在", "保存在", "安置在", "安置于", "搁在", "摆在", "放在")
RESULT_CUES = ("过了", "完成后", "罢", "结束了", "完毕后")
ATTRIBUTES = ("所在的房间", "所在的地点", "所在的位置", "存放的位置", "的存放地点",
              "的收纳位置", "的当前位置", "的位置", "的地点")
AFFIRMATIVE_ID = ("已经确定为", "确定为", "已确定是", "确定是", "就是", "是")
REFERENCE_PARTICLES=("而","且","并且")
RECORD_SUFFIXES=("记录","登记","记载")
AFFIRMATION_CODA=("确实如此","没有记错","没记错","没有移动","不会移动","未曾移动")
ROOM_MODIFIERS=frozenset(("接待","档案","维修","修理","审阅","放映","音乐","舞蹈","收发",
      "保管","器材","设备","工具","图书","读书","电脑","储藏","实验","书","工作","会议","手术",
      "练习","讲习","答辩","备课","训练","安保","调度","北","南","东","西","西厢","东厢","资料"))
ROOM_HEADS=("房间","屋","室","厅","房","间")
MATERIALS=frozenset(("木","纸","竹","铁","布","塑料","透明","麻布","帆布","铝","陶","皮"))
VESSEL_HEADS=("笔袋","胶袋","布袋","药盒","篮子","抽屉","保温桶","匣","囊","桶","柜","袋","箩","箱","盒","罐","筐")
PHYSICAL_HEADS=("帽","扣","套","笔","珠","签","圈","夹","芯","钉","针","架","球","条","牌","板","勺","片","券","刀","罩")
PHYSICAL_MODS=frozenset(("金","木","瓷","银","铜","铁","塑料","纸","玻璃","笔","书","领","帽","枪","卡","胸",
     "校","眉","发","耳","皮","袖","瓶","胶","琴","尺","墨","铅笔","刻","口琴","钥匙","剪","竹","放大","便"))
ROOM_ASKS=("接下来","最后","最终","房间","哪间","哪个地方","什么地方","往哪里","去哪里","哪儿找",
           "上哪","哪儿去","取到","拿得到","好找到","当前位置","所在的房间", "何处")

AMBIENT = ("收拾时", "整理时", "核对过了", "核实过了", "目前已确认", "现在",
           "我核对过", "我亲眼见到", "我确认", "我核实过")
ASSERTED_PREFIX = ("我亲眼见到", "亲眼见到")
PLACEMENT_TAILS = ("去存放了", "保管", "存放好了", "存放", "着", "了", "呢", "啊")
LOCALIZERS = ("里面", "里边", "内部", "上面", "边上", "底下", "里", "中", "内", "上")
WH = ("在哪个房间", "在哪个地方", "在哪间房", "在哪间屋", "什么地方", "哪个房间",
      "哪个地方", "哪间房", "哪间屋", "哪里", "哪儿", "何处", "在哪")
LOOKUP = ("能取到", "可以取到", "可以找到", "能找到", "拿得到", "好找到", "取到", "找到",
          "寻到", "寻回", "去找", "找", "取", "拿")
POSITION = ("的当前位置", "的当前地点", "此时所在的房间", "现在所在的房间",
            "所在的房间", "的位置", "的地点", "所在位置")
ACT_REFERENCES = ("它", "它们", "这个", "那个", "其")
DEFINITE = ("那个", "这个", "那件", "这件", "该", "同一个")
DENIAL = ("并没有", "并不", "没有", "未曾", "不曾", "不", "没", "未")
REPAIR_LEADS = ("事实上", "其实", "实际上", "正确的是")
PUNCTUATION = "，；。！？：、!?;:,"
# Reviewed role-eligible root vocabulary. Shared nominal analyses may supersede it.
# Ordinary heads cover families of places/fixtures beyond the historical panel.
LEXICON = {
    "room": "活动室 休息室 书房 画室 地下室 客房 储藏间 机房 控制室 器材室 储物室 门卫室",
    "venue": "会议厅 会客厅 大堂 观测站 展馆 美术馆 车站 停车场 候车厅",
    "container": "档案袋 塑料袋 手提袋 行李包 铅笔盒 文件箱 文件袋 铁柜 抽屉 储物柜 收纳盒 餐盒 陶罐",
    "artifact": "听诊器 磁带 画片 手电筒 计时器 罗盘 指南针 眼镜 胶卷 卡尺 放大镜 推车 车票 盖子",
}
DOMAIN_TYPES = {word:typ for typ,words in LEXICON.items() for word in words.split()}


@dataclass(frozen=True)
class Layout:
    kind: str
    span: tuple[int,int]
    theme: tuple[int,int] | None
    location: tuple[int,int] | None
    anchor: tuple[int,int]
    family: str
    polarity: tuple[int,int] | None = None


def _peel(text, lo, end, terms):
    changed = False
    while lo < end:
        cue = next((cue for cue in terms if end-len(cue)>lo and text.endswith(cue,lo,end)), None)
        if cue is None:
            break
        changed = True
        end -= len(cue)
    return end, changed


def _clean_place(text, lo, hi, family):
    hi, _ = _peel(text,lo,hi,PLACEMENT_TAILS)
    # Keep an attached localizer out of the core nominal span. Do not strip a
    # lexical room suffix from a name such as the "中" of an actual lexical item.
    for suffix in LOCALIZERS:
        if hi-len(suffix)>lo+1 and text.endswith(suffix,lo,hi):
            return hi-len(suffix)
    return hi


def _clause(text, begin, end):
    while end>begin and text[end-1] in PUNCTUATION:
        end-=1
    # A comma after a recognized confirmation or scene-time frame may be used
    # as a boundary. Arbitrary clauses and reported complement are excluded.
    comma = text.find("，",begin,end)
    if (comma>=begin and (text[begin:comma] in AMBIENT or text[begin:comma].endswith(RESULT_CUES))):
        begin=comma+1
    elif comma>=begin:
        coda=text[comma+1:end]
        if coda in AFFIRMATION_CODA or (
                any(coda.startswith(("这条"+term,"这个"+term)) for term in RECORD_SUFFIXES)
                and coda.endswith(AFFIRMATION_CODA)):
            end=comma
    if begin<end and text.startswith(ASSERTED_PREFIX,begin,end):
        prefix=next(term for term in ASSERTED_PREFIX if text.startswith(term,begin,end))
        begin+=len(prefix)
    return begin,end


def _spatial_layouts(text, begin, end, *, repair=False):
    """Closed typed span contracts for simple state and placement results."""
    begin,end=_clause(text,begin,end)
    if begin>=end or any(ch in PUNCTUATION for ch in text[begin:end]):
        return
    scope=scope_authority(text[begin:end],begin)
    if scope.authority not in {Authority.AFFIRMED,Authority.DENIED}:
        return
    from solver02.memory import TIME_CUES
    starts=(*TIME_CUES,*REFERENCE_PARTICLES)
    lo=strip_cues(text,begin,end,(*REPAIR_LEADS,*starts) if repair else starts)
    double=scope.marker in DOUBLE_DENIAL
    yield from _spatial_attributes(text,lo,end,repair)
    # Overt disposal/passive marks the object boundary. Multiple markers
    # still require a full nominal span; a suffix alone cannot invent the actor.
    disposal=max(text.find("把",lo,end),text.find("将",lo,end))
    passive=text.find("被",lo,end)
    for at in range(lo+1,end-1):
        anchor=next((word for word in (*MOVEMENT,*STATE) if text.startswith(word,at,end)),None)
        if anchor is None:
            continue
        stop=at+len(anchor)
        location_begin=stop+int(text[stop:stop+1]=="了")
        location_end=_clean_place(text,location_begin,end,anchor)
        if not location_begin<location_end:
            continue
        negative=scope.authority==Authority.DENIED
        if (negative or double) and (anchor not in STATE or scope.span[1]!=at):
            continue
        topic_end=scope.span[0] if negative or double else at
        topic_end,adverbial=_peel(text,lo,topic_end,STATE_CUES)
        topic_begin=lo
        family="locative-state"
        if anchor in MOVEMENT or disposal>=lo or passive>=lo:
            stative_passive=passive>=lo and any(text.startswith("被"+verb,passive,end)
                                                 for verb in STATIVE_PLACEMENT)
            overt_result=("了" in anchor or text[stop:stop+1]=="了" or text[end-1:end]=="了"
                          or repair or adverbial or stative_passive)
            if not overt_result or negative:
                continue
            if lo<=disposal<topic_end:
                # A leading bare 把 followed by an imperfective overt verb may be a request.
                topic_begin=disposal+1
            if lo<passive<topic_end:
                topic_end,_=_peel(text,lo,passive,STATE_CUES)
            family="locative-result"
        elif anchor in {"放在","摆在","搁在"} and not (adverbial or repair or text[end-1:end] in "着了呢啊"):
            # A disambiguating subject boundary alone does not establish perfective placement.
            continue
        if topic_begin<topic_end:
            yield Layout("denial" if negative else "repair" if repair else "premise",
                         (begin,end),(topic_begin,topic_end),(location_begin,location_end),(at,stop),family,
                         scope.span if double else None)


def _spatial_attributes(text,lo,hi,repair):
    for attribute in ATTRIBUTES:
        at=text.find(attribute,lo,hi)
        if at<=lo:
            continue
        edge=at+len(attribute)
        begin=next((edge+len(b) for b in AFFIRMATIVE_ID if text.startswith(b,edge,hi)),None)
        if begin is not None:
            end=_clean_place(text,begin,hi,"locative-attribute")
            if begin<end:
                yield Layout("repair" if repair else "premise",(lo,hi),(lo,at),(begin,end),
                             (at,begin),"locative-attribute-equation")
    if text.startswith("在",lo,hi):
        for verb in ("能够找到","可以找到","能找到","可找到","能取到","可取到"):
            at=text.find(verb,lo+1,hi)
            if at>lo+1 and at+len(verb)<hi:
                place_end=_clean_place(text,lo+1,at,"inverse")
                yield Layout("repair" if repair else "premise",(lo,hi),(at+len(verb),hi),
                             (lo+1,place_end),(lo,lo+1),"locative-availability")


def _query_layouts(text):
    """Locate wh span and its overt topic, or a licensed discourse ellipsis."""
    from scvc02.scope import top_offsets

    offsets=set(top_offsets(text,0,len(text)))
    for at in sorted(offsets):
        word=next((q for q in WH if text.startswith(q,at) and
                   all(p in offsets for p in range(at,at+len(q)))),None)
        if not word:
            continue
        end=at+len(word)
        start=max((i+1 for i in offsets if i<at and text[i] in PUNCTUATION),default=0)
        before=at
        if not word.startswith("在"):
            head=next((head for head in STATE if text.endswith(head,start,before)),None)
            if head:
                before-=len(head)
        before,_=_peel(text,start,before,(*STATE_CUES,"究竟","到底","最终","具体","是","能"))
        surface_begin=strip_cues(text,start,before,("那么","请问","这会儿","眼下","现在"))
        if surface_begin<before:
            yield Layout("query",(0,len(text)),(surface_begin,before),None,(at,end),"locative-wh-before")
        if start>0 and (surface_begin>=before or text[surface_begin:before] in ACT_REFERENCES
                        or text[surface_begin:before] in ("我得去","应去","我该去","应往","应到")):
            # A speaker's purpose can name the argument of a later wh-clause.
            # This links only query slots. It cannot create an assertion.
            prior_start=max((i+1 for i in offsets if i<start-1 and text[i] in PUNCTUATION),
                            default=0)
            for verb in ("想找到","想取回","想拿回","想领取","若要取","若要拿","如果要取",
                         "要取回","准备寻找","想找","想拿","要取","查找"):
                point=text.find(verb,prior_start,start-1)
                if point<0:
                    continue
                subject_begin=point+len(verb)
                subject_end,_=_peel(text,subject_begin,start-1,("的话",))
                if subject_begin<subject_end:
                    yield Layout("query",(0,len(text)),(subject_begin,subject_end),None,
                                 (at,end),"locative-purpose-anaphora")
        right=end
        while right<len(text):
            verb=next((verb for verb in (*LOOKUP,"能","可","才","就","放着") if text.startswith(verb,right)),None)
            if verb is None:
                break
            right+=len(verb)
        final=len(text.rstrip("。！？?吗么呀呢啊"))
        if end<right<final:
            yield Layout("query",(0,len(text)),(right,final),None,(at,end),"locative-wh-after")
    if (text.startswith(("请指出","请说出","请告诉","想问","我想知道"))
            or text.rstrip("。！？?").endswith(("的位置","的地点","所在的房间")) and "？" in text):
        for cue in POSITION:
            at=text.find(cue)
            if at>0:
                start=strip_cues(text,0,at,("请指出","请说出","请告诉","想问","我想知道","我","一下"))
                if start<at:
                    yield Layout("query",(0,len(text)),(start,at),None,(at,at+len(cue)),"locative-attribute")


def _exact_mentions(worlds, label):
    """Read a descriptor only where all alternatives preserve the same identity."""
    matches=[]
    for world in worlds:
        found=[m for m in world.mentions if m.name==label or json.loads(m.node).get("name")==label]
        if len(found)!=1:
            return None
        matches.append(found[0])
    if not matches or any(m.identity!=matches[0].identity or m.descriptor!=matches[0].descriptor for m in matches):
        return None
    return matches[0]


def _morphological_nominals(surface):
    """Provide typed heads only for reviewed modifier classes and compounds."""
    from scvc02.engine import Nominal,entity

    for heads,prefixes,semantic_type,family in (
            (ROOM_HEADS,ROOM_MODIFIERS,"room","room-function"),
            (VESSEL_HEADS,MATERIALS,"container","container-material"),
            (PHYSICAL_HEADS,PHYSICAL_MODS,"artifact","artifact-function-or-material")):
        for head in heads:
            if not surface.endswith(head):
                continue
            stem=surface[:-len(head)]
            if stem in prefixes:
                graph=entity(surface,semantic_type)
                ref=PREFIX+"GRAMMAR:"+family
                # Store known composition as provenance; keep the overt label
                # stable for the same scoped phrase across assertions/queries.
                yield Nominal(graph,3,(ref,))


def _type_options(session, work, span, role, *, established=False):
    from scvc02.engine import Nominal
    from scvc02.teacher import is_a

    lo,hi=span
    if not lo<hi or hi-lo>24:
        return ()
    label=work.text[lo:hi]
    if any(c in label for c in PUNCTUATION) or scope_authority(label).authority is not Authority.AFFIRMED:
        return ()
    normalized=label
    for prefix in DEFINITE:
        if label.startswith(prefix) and len(label)>len(prefix):
            normalized=label[len(prefix):]
            break
    proven=_exact_mentions(session.worlds,label) or _exact_mentions(session.worlds,normalized)
    if proven:
        graph={**json.loads(proven.node),"referent_id":proven.identity}
        graph.pop("determiner",None)
        graph.pop("quantity",None)
        if role.accepts(graph):
            refs=tuple(v for v in (graph.get("sense"),"T:conversation-antecedent") if v)
            return (Nominal(graph,8,refs),)
    if established or label.startswith(DEFINITE):
        return ()
    nominees=tuple(n for n in work.nominal(lo,hi) if n.certain and n.graph.get("kind")=="entity"
                 and n.graph.get("type") not in {"entity","unknown","any",None}
                 and not n.graph.get("relative") and not n.graph.get("attributed_to")
                 and n.graph.get("quantity") in (None,1) and role.accepts(n.graph)
                 and (role.name!="theme" or is_a(n.graph["type"],"thing")))
    if nominees:
        return nominees[:3]
    typ=DOMAIN_TYPES.get(normalized)
    if typ:
        from scvc02.engine import entity
        graph=entity(normalized,typ)
        if role.accepts(graph):
            return (Nominal(graph,4,(PREFIX+"LEX:"+normalized,)),)
    return tuple(n for n in _morphological_nominals(normalized) if role.accepts(n.graph))[:3]


def _candidate_event(session, work, frame, layout):
    from scvc02.engine import canonical
    from solver02.memory import _resolve
    from hashlib import sha256

    left,right=frame.roles
    subjects=_type_options(session,work,layout.theme,left,established=layout.kind=="repair")
    if layout.kind=="query":
        variable={"kind":"variable","name":"哪里","type":"location"}
        places=((variable,("T:question-variable",)),)
    else:
        places=tuple((n.graph,n.evidence) for n in _type_options(session,work,layout.location,right))
    for subject in subjects:
        if layout.kind=="query" and not any(
                _resolve(world,subject.graph,accepted_reference=True)[0] for world in session.worlds):
            continue
        for value,refs in places:
            graph={"kind":"event","predicate":"located","roles":{"theme":subject.graph,"location":value}}
            scope={"query":"question","denial":"negation","repair":"correction"}.get(layout.kind)
            if scope is not None:
                graph={"kind":"operator","operator":scope,"args":[graph]}
            evidence=tuple(dict.fromkeys((*frame.evidence,*subject.evidence,*refs,PREFIX+layout.family,
                       *({"repair":("T:explicit-correction",),"denial":("T:unary-scope:negation",)}.get(layout.kind,())))))
            path=("args",0) if scope else ()
            witness={}
            for role, span, source in (("theme",layout.theme,subject.evidence),("location",layout.location,refs)):
                if span and source:
                    witness[(*path,"roles",role)]={"span":span,"surface":work.text[slice(*span)],"refs":source}
            validation=session.engine.validator.validate(graph,evidence,text=work.text,
                       construction="sl02-dialogue-"+layout.family,witnesses=witness)
            if validation.valid and validation.complete:
                yield {"candidate_id":"sl02d:"+sha256(canonical(graph).encode()).hexdigest()[:20],
                       "graph":graph,"evidence":evidence,"issues":[],"graded_score":0.0,
                       "sl02_layout":layout}


def _scope_accepts(graph, span):
    scope=scope_authority(span).authority
    if graph.get("operator") in {"negation","not_actual"}:
        return scope is Authority.DENIED
    return scope is Authority.AFFIRMED


def _query_row(row):
    return row["graph"].get("operator")=="question"


def _evidence_metadata(layout, offsets):
    def raw(span):
        if span is None:
            return None
        start,end=span
        return (offsets[start],offsets[end-1]+1)
    return {"family":layout.family,"kind":layout.kind,"scope":raw(layout.span),
            "theme":raw(layout.theme),"location":raw(layout.location),"anchor":raw(layout.anchor)}


class CommitmentSession:
    """A bounded predicate-to-claim contract layered on the frozen session."""

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.sl02_pending=[]
        self._sl02_active=None

    def _d_emit(self,stage,kind,code,detail=None):
        obs=self.engine.fda_request.get()
        if obs:
            obs.event(stage,kind,code,detail if obs.full else None)

    def _d_rows(self,text):
        from solver02.memory import _surface

        offsets=[i for i,ch in enumerate(text) if not ch.isspace()]
        surface=_surface(text)
        if not surface or len(surface)>128:
            return (),0
        repair=repair_offset(surface)
        layouts=list(_query_layouts(surface))
        is_question=bool(layouts or surface.endswith(("？","?","吗","么")))
        if not is_question:
            begin=repair or 0
            layout_spans=[(begin,len(surface))]
            # Strong boundaries may separate a second independent assertion.
            # An unclosed conditional keeps its following consequent quarantined.
            if repair is None:
                from scvc02.scope import top_offsets
                points=[i for i in top_offsets(surface,0,len(surface)) if surface[i] in "；。"]
                if points and not surface.startswith(("若","如果","假设","倘若","要是")):
                    edges=[0,*[i+1 for i in points if i+1<len(surface)],len(surface)]
                    layout_spans=list(zip(edges,edges[1:])) if len(edges)>2 else layout_spans
            for lo,hi in layout_spans:
                layouts.extend(_spatial_layouts(surface,lo,hi,repair=repair is not None))
        if not layouts:
            return (),0
        layouts=tuple(dict.fromkeys(layouts))
        frame=self.engine.frame_contract("located")
        if frame is None:
            return (),0
        work=self.engine.analysis_type(self.engine,surface,"b",min(self.budget,DIALOGUE_BUDGET),
                                       self._context(),False,8,False,forest=None)
        rows=[]
        for layout in layouts[:VOICE_CAP]:
            metas=_evidence_metadata(layout,offsets)
            self._d_emit("sl02_dialogue_layout","PROPOSE","TYPED_LAYOUT",metas)
            for row in _candidate_event(self,work,frame,layout):
                row["sl02_span"]=metas
                rows.append(row)
                self._d_emit("sl02_dialogue_layout","RETAIN","VALID_LOCATIVE_PROJECTION",{"layout":metas,
                             "candidate":row["candidate_id"],"evidence":row["evidence"]})
        if work.exhausted or len(layouts)>VOICE_CAP:
            obs=self.engine.fda_request.get()
            if obs:
                obs.recorder.mark_limit("sl02_dialogue_layout")
        unique={}
        for row in rows:
            unique.setdefault(row["candidate_id"],row)
        return tuple(unique.values())[:self.max_alternatives],work.used

    def _candidates(self,result):
        rows,omitted=super()._candidates(result)
        active=self._sl02_active
        if active is None or "trace" not in result:
            return rows,omitted
        if active.get("parsed") is result:
            return active["admitted"]
        from solver02.memory import _parts, _attested, _slots, _blocked_surface, _query, EFFECTS
        surface=active["surface"]
        forced=repair_offset(surface) is not None
        parsed_query=False
        parsed_location=False
        for row in rows:
            graph=row["graph"]
            if _query_row(row) and len(graph.get("args",()))==1:
                frame=self.engine.frame_contract(graph["args"][0].get("predicate"))
                if frame and frame.effect=="located" and _query(frame,graph,row,surface):
                    parsed_query=True
            for event,local,path,kind in _parts(graph,surface,row):
                frame=self.engine.frame_contract(event.get("predicate"))
                effect=EFFECTS.get(frame.effect) if frame else None
                if not effect or effect[0]!="location" or kind!="affirmative":
                    continue
                required=effect[1:]
                if (not _attested(row,frame) or not _slots(row,event,path,required)
                        or _blocked_surface(local,frame) or
                        scope_authority(local).authority is not Authority.AFFIRMED):
                    continue
                nodes=event["roles"]
                if not all(role.accepts(nodes.get(role.name)) for role in frame.roles if role.name in required):
                    continue
                actor=next((r for r in frame.roles if r.name in {"agent","actor"}),None)
                if frame.effect=="place" and actor and actor.name in nodes and (
                        not _slots(row,event,path,(actor.name,)) or not actor.accepts(nodes[actor.name])):
                    continue
                parsed_location=True
        # Reuse a supported canonical query or state. Ordinary requests pay no
        # additional nominal search when the inherited locative path is enough.
        scope=scope_authority(surface)
        if not forced and (parsed_query or parsed_location and scope.authority is Authority.AFFIRMED
                           and scope.marker not in DOUBLE_DENIAL):
            lifted,used=(),0
        else:
            lifted,used=self._d_rows(active["text"])
        if lifted:
            rows=list(lifted)
        active.update(parsed=result,admitted=(rows,omitted),work=used)
        return rows,omitted

    def _update(self,rows,record,surface):
        from solver02.memory import _parts

        approved=[]
        blocked=[]
        repair=repair_offset(surface)
        for row in rows:
            lifted=row.get("sl02_layout")
            pieces=list(_parts(row["graph"],surface,row))
            aligned=(repair is None or len(affected(self.worlds,surface))==1)
            if lifted and lifted.kind=="repair":
                aligned=(len(affected(self.worlds,surface))==1 and
                         scope_authority(surface[slice(*lifted.span)]).authority is Authority.AFFIRMED)
            elif lifted:
                local=surface[slice(*lifted.span)]
                aligned=_scope_accepts(row["graph"],local)
            elif aligned:
                aligned=all(_scope_accepts(row["graph"] if kind=="denial" else event,local)
                            for event,local,_,kind in pieces)
                if repair is not None and not any(kind=="correction" for *_,kind in pieces):
                    aligned=False
            if aligned:
                approved.append(row)
            else:
                scope=scope_authority(surface)
                blocked.append({"world":(),"candidate":row.get("candidate_id"),
                                "asserted_paths":[{"outcome":scope.authority.value
                                      if scope.authority is not Authority.AFFIRMED else "UNALIGNED_SCOPE_OR_REPAIR",
                                      "span":scope.span}]})
                self._d_emit("sl02_commitment","REJECT",blocked[-1]["asserted_paths"][0]["outcome"],
                             {"span":scope.span,"turn":record.identity})
        # Independently scoped positive clauses pass just their declared local
        # token span to the original guard and binding code. Multiple branches
        # over one clause remain alternatives. Other incoming rows use the
        # inherited proof's own per-operand locations.
        groups={}
        for row in approved:
            layout=row.get("sl02_layout")
            local=(surface[slice(*layout.span)] if layout is not None and repair is None else surface)
            if layout is not None and layout.polarity is not None and repair is None:
                lo,hi=layout.polarity
                offset=layout.span[0]
                if (surface[lo:hi] not in DOUBLE_DENIAL or hi!=layout.anchor[0]
                        or scope_authority(local).authority is not Authority.AFFIRMED):
                    continue
                local=local[:lo-offset]+local[hi-offset:]
                row={**row,"evidence":(*row["evidence"],PREFIX+"SCOPE:cancel-direct-double-negation")}
            groups.setdefault(local,[]).append(row)
        outcomes=list(blocked)
        dropped=0
        changed=False
        for local, candidates in groups.items():
            note,cut,delta=super()._update(candidates,record,local)
            outcomes.extend(note)
            dropped+=cut
            changed|=delta
        return outcomes,dropped,changed

    def _query_worlds(self,rows,surface):
        from solver02.memory import WH_WORDS

        declared=any(_query_row(row) and row.get("sl02_layout") for row in rows)
        normalized=surface
        if declared and not (any(w in surface for w in WH_WORDS) or surface.endswith(("？","吗","么"))):
            normalized+="？"
        answer=super()._query_worlds(rows,normalized)
        if declared and any(cue in surface for cue in ROOM_ASKS) and answer["value"] is not None:
            from scvc02.teacher import is_a
            worlds={world.choices:world for world in self.worlds}
            choices=[h for h in answer["hypotheses"] if answer["value"] in h.get("values",())]
            def terminal(hypothesis):
                links=hypothesis.get("support",())
                world=worlds.get(hypothesis["world"])
                if not links or world is None:
                    return False
                terminal_id=links[-1].get("value")
                return any(m.identity==terminal_id and is_a(json.loads(m.node)["type"],"location")
                           for m in world.mentions)
            if not choices or not all(terminal(row) for row in choices):
                self._d_emit("sl02_commitment","REJECT","REQUESTED_LOCATION_TERMINAL_UNSUPPORTED")
                answer={**answer,"value":None,"alternatives":[],"status":"UNKNOWN",
                        "common_location_prefix":[],"sl02_insufficient_terminal":True,
                        "hypotheses":[{**h,"values":(),"reason":"REQUESTED_LOCATION_TERMINAL_UNSUPPORTED"}
                                      if h.get("values") else h for h in answer["hypotheses"]]}
        involved=[h for h in answer["hypotheses"] if h.get("values") and
                   blocks(self.sl02_pending,h.get("support",()))]
        if not involved:
            return answer
        # Keep diagnostic reasons and cite the pending repair independently,
        # without retaining stale values in alternatives or the returned trace.
        hypotheses=[({**h,"values":(),"support":(),"reason":"PENDING_SLOT_DEPENDENCY"}
                     if h in involved else h) for h in answer["hypotheses"]]
        self._d_emit("sl02_commitment","REJECT","QUERY_DEPENDS_ON_PENDING_CORRECTION")
        return {**answer,"value":None,"alternatives":[],"status":"UNKNOWN","common_location_prefix":[],
                "hypotheses":hypotheses,"sl02_pending_correction":True}

    def _pending_slots(self,worlds,surface):
        from solver02.memory import _time

        start=repair_offset(surface)
        if start is None:
            return None
        if scope_authority(surface[start:]).authority not in {Authority.AFFIRMED,Authority.DENIED}:
            return None
        targets=affected(worlds,surface)
        time=_time(surface[start:],{})
        positives=[c for w in worlds for c in w.claims if c.polarity=="positive" and c.time==time]
        if targets:
            slots=frozenset(c.slot for c in positives if c.subject in targets and c.relation=="location")
        elif positives and (start==len(surface) or surface.startswith((*REPAIR_LEADS,*ACT_REFERENCES),start)):
            # Elliptic repair is suspended at the latest positive clause's
            # slots, never propagated to every entity in the conversation.
            latest=max(c.turn for c in positives)
            slots=frozenset(c.slot for c in positives if c.turn==latest)
        else:
            slots=frozenset()
        return Pending("",frozenset(slot[1] for slot in slots),slots,broad=False)

    def _reconfirm_pending(self,record):
        """An overt later statement can resolve one suspended slot consistently."""
        if not self.sl02_pending:
            return False
        candidates={slot for pending in self.sl02_pending if pending.turn<record.identity for slot in pending.slots}
        repaired=set()
        for relation,subject,time in candidates:
            slot=(relation,subject,time)
            referring=[w for w in self.worlds if any(m.identity==subject for m in w.mentions)]
            values=[{c.value for c in w.claims if c.polarity=="positive" and c.slot==slot
                     and c.turn==record.identity} for w in referring]
            if values and len(values[0])==1 and all(row==values[0] for row in values):
                repaired.add(slot)
        if not repaired:
            return False
        filtered=[]
        for world in self.worlds:
            obsolete=[c for c in world.claims if c.slot in repaired and c.turn<record.identity]
            stale={(c.subject,c.turn,c.time) for c in obsolete}
            assertions=tuple(a for a in world.assertions if not (
                             a.predicate in {"located","place","contain"}
                             and (dict(a.roles).get("theme"),a.turn,a.time) in stale))
            filtered.append(replace(world,claims=tuple(c for c in world.claims if c not in obsolete),
                                    assertions=assertions))
        self.worlds=tuple(filtered)
        pending=[]
        for p in self.sl02_pending:
            slots=p.slots-repaired
            if slots or not p.slots:
                pending.append(replace(p,slots=slots,targets=frozenset(slot[1] for slot in slots)))
        self.sl02_pending=pending
        self._d_emit("sl02_commitment","ASSERT","PENDING_SLOT_RECONFIRMED",{"count":len(repaired)})
        return True

    def _turn(self,record,trace):
        from solver02.memory import _surface
        from fda.core import digest

        surface=_surface(record.text)
        initial=self.worlds
        prior_pending=tuple(self.sl02_pending)
        previous=self._sl02_active
        self._sl02_active={"text":record.text,"surface":surface}
        try:
            result=super()._turn(record,trace)
            branch_work=self._sl02_active.get("work",0)
        finally:
            self._sl02_active=previous
        pending=self._pending_slots(initial,surface)
        if pending is not None:
            remaining=frozenset(slot for slot in pending.slots if not all(any(
                     c.slot==slot and c.turn==record.identity and c.polarity=="positive" for c in w.claims
                     ) for w in self.worlds if any(m.identity==slot[1] for m in w.mentions)))
            if remaining!=pending.slots:
                pending=replace(pending,slots=remaining,targets=frozenset(slot[1] for slot in remaining))
            if remaining:
                self.sl02_pending.append(replace(pending,turn=record.identity))
                self._d_emit("sl02_commitment","ASSERT","CORRECTION_SLOT_SUSPENDED",{"count":len(remaining)})
            elif not pending.slots:
                self._d_emit("sl02_commitment","VERIFY","CORRECTION_APPLIED_OR_NO_EXACT_TARGET")
        self._reconfirm_pending(record)
        if tuple(self.sl02_pending)!=prior_pending and result["state"]["revision_before"]==self.revision:
            self.revision+=1
        if result.get("trace") and "memory" in result["trace"]:
            result["state"]["revision_after"]=self.revision
            if self.sl02_pending:
                result["state"]["sl02_pending_correction"]=True
            memory=result["trace"]["memory"]
            if branch_work or self.sl02_pending:
                memory["sl02_commitment"]={"extra_layout_work":branch_work,"pending":len(self.sl02_pending),
                     "scope_version":"1","pending_slot_fingerprint":digest([(p.turn,sorted(p.slots))
                                                                           for p in self.sl02_pending])}
        return result

    def _change_activation(self,identity,*,active):
        if identity not in {t.identity for t in self._history} or (identity not in self._retracted)==active:
            return super()._change_activation(identity,active=active)
        previous=self.sl02_pending
        self.sl02_pending=[]
        try:
            return super()._change_activation(identity,active=active)
        except Exception:
            self.sl02_pending=previous
            raise


def install_commitment(engine):
    """Install only on this fresh FDA-backed research engine."""
    from solver02.memory import GradedSession

    if not hasattr(engine,"fda_session_type"):
        raise ValueError("SL02 commitment requires the FDA runtime seam")
    if "graded-memory" in engine.disabled:
        return engine
    if getattr(engine,"_sl02_commitment_installed",False):
        raise ValueError("construct a fresh session engine")
    engine._sl02_commitment_installed=True
    frame=engine.frame_contract("located")
    if frame:
        # Keep the canonical located identity and frame's existing source proof.
        # Reviewed surfaces affect only this engine and typed dialogue proposals.
        engine.frames_by_key["located"]=replace(frame,forms=tuple(dict.fromkeys((*frame.forms,*STATE,*MOVEMENT,*ATTRIBUTES))))
        engine.frame_contract.cache_clear()
    observed=engine.fda_session_type
    engine.fda_session_type=type("SL02ObservedSession",(CommitmentSession,observed),{})
    factory=engine.fda_session_factory
    base=factory.func if factory else GradedSession
    engine.fda_session_factory=partial(type("SL02Session",(CommitmentSession,base),{}),engine)
    return engine
