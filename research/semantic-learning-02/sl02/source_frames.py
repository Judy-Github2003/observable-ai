"""Codex, 2026-12-02. Install source-scoped contracts and compile bounded layouts."""
from collections import defaultdict
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import re

from .source_specs import BY_FORM, CONTRACTS

SCHEME = 'oa.sl02.source-contracts.v1'
SOURCE_VERSION = '000c985a968580588176e383dd4767c2d7b2b2ab'
TRAIN_PIN = '9914f7bd5f00a1e1bb37ffed0278bf76585b2d28dfe6ebe99fa9b095affdfd8a'
LICENSE_PIN = 'c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4'
EVIDENCE_PREFIX = 'OA:SC02:EVIDENCE:'
CLASS_CUES = ('一种', '一类', '一项', '一位', '一名', '一种类', '一种类型', '一门')
OFFICE_CUES = ('经理','主任','院长','校长','组长','市长','总裁','委员','代表','助理','部长','负责人','官员')
LOCATIVE_ENDINGS = ('里面','里头','当中','之中','以内','以内','附近','里','内','中','下','间','上','旁','外')
LOCATIVE_HEADS = ('仓库','库房','教室','会议室','工厂','小区','仓','城市','操场','图书馆','市场','村庄','广场','实验室','柜子','房','盒子','箱子','教室','地区','学校','机构','部门','大楼','车间','室')
SKILL_VERBS = ('操作', '驾驶', '编程', '演奏', '使用', '修理', '装配', '翻译', '游泳', '阅读')
FUTURE_ENDINGS = ('明天','后天','明年','来年','即将','随后', '将')
MEASURE_CUES = frozenset('0123456789０１２３４５６７８９一二三四五六七八九十百千万亿零两点％%元米吨倍度升秒分')
HOLDER_HINTS = ('公司', '他们', '她们', '同学', '老师', '学生', '团队', '机构', '基金会','社区','居民','企业','代表', '选手','员工','她','他','我','你','父亲','母亲')
SCOPE_BARRIERS = ('如果','据说','传闻','虽然','是否','听说','可能','据悉','只要','除非','即使','尚未','未必','或许','但','因为')
SAFE_REUSE_ALIASES = {'sl02-establish': ('建立', '组建'), 'cause-action': ('令',)}
SEPARATORS = frozenset('，。！？；：、：“”‘’「」『』()（）')


@dataclass(frozen=True, slots=True)
class LayoutHint:
    key: str
    slots: tuple[tuple[str, tuple[int, int]], ...]
    aspect: str | None
    polarity: tuple[str, ...]
    evidence: tuple[str, ...]


def _looks_like_location(left):
    return bool(left) and left.endswith((*LOCATIVE_ENDINGS,*LOCATIVE_HEADS))


def select_contract(contract, form, lhs, rhs, *, strict_native=False):
    """Scope one interpretation. Native projection applies more lexical checks.

    Runtime also tests the actual Role types. A source surface never settles a
    difference between like-shaped meanings on its own.
    """
    grammar=contract.grammar
    if lhs.startswith(SCOPE_BARRIERS):
        return False
    if strict_native and grammar in {'svo','content','pivotal'} and form in ('做','说','称','见','看','要','表示','开始','到','反映','体现','影响','导致','造成','引发','涉及','让','令','使'):
        # These ambiguous forms require a separately attested discriminator;
        # do not turn a shape-only CPB row into supervised sense identity.
        if form in ('说','称','表示') and grammar=='content':
            if contract.key.endswith('claim-attributed') and form=='称':
                return False  # keep known say/claim distinction unresolved
            return any(cue in rhs for cue in ('已经','预计','正在','将','可以','还会','不能','曾经','表示'))
        if form=='到' and contract.key=='arrive':
            return _looks_like_location(rhs)
        if form in ('让','令','使') and grammar=='pivotal':
            return bool(lhs and rhs)
        return False
    if grammar=='class-marker':
        return rhs.startswith(CLASS_CUES)
    if grammar=='identity-marker':
        return form!='是' or lhs.endswith(('就','也就'))
    if grammar=='office-marker':
        return rhs.endswith(OFFICE_CUES)
    if grammar=='locative':
        return _looks_like_location(lhs)
    if grammar=='loc-object':
        return _looks_like_location(rhs)
    if grammar=='possess-overt':
        return not _looks_like_location(lhs) and (not strict_native or lhs.startswith(HOLDER_HINTS) or lhs.endswith(HOLDER_HINTS))
    if grammar=='weigh-marker':
        return form!='称' or rhs.startswith(('重','重量','一称'))
    if grammar=='skill-marker':
        return rhs.startswith(SKILL_VERBS)
    if grammar=='future-marker':
        return form.startswith('将') or lhs.endswith(FUTURE_ENDINGS)
    if grammar=='measure-marker':
        return bool(rhs) and rhs[0] in MEASURE_CUES and any(c in MEASURE_CUES for c in rhs)
    if grammar=='prefix-content':
        return not lhs
    if strict_native and contract.key.endswith('signify'):
        return lhs.endswith(('符号','标志','数字','表','说明','曲线','编码','记号'))
    return True


def _read_attestations(overlay):
    if overlay is None:
        return {},None
    raw=Path(overlay).read_bytes()
    obj=json.loads(raw)
    meta=(obj.get('schema'), obj.get('source_version'), obj.get('train_sha256'), obj.get('license_sha256'))
    if meta!=(SCHEME,SOURCE_VERSION,TRAIN_PIN,LICENSE_PIN) or set(obj)-{
        'schema','source_version','train_sha256','license_sha256','contracts','origins'}:
        raise ValueError('source contract overlay uses different source pins or layout schema')
    known={c.identity for c in CONTRACTS}
    validated={}
    for key, row in obj['contracts'].items():
        witnesses=row['witnesses']
        if key not in known or set(row)!={'documents','witnesses'} or type(row['documents']) is not int or not 0<=len(witnesses)<=min(8,row['documents']):
            raise ValueError('invalid source attestation range')
        if not all(isinstance(v,str) and re.fullmatch(EVIDENCE_PREFIX+r'[a-f0-9]{64}',v) for v in witnesses):
            raise ValueError('source witness is not a pinned normalized record')
        validated[key]=tuple(witnesses)
    return validated,hashlib.sha256(raw).hexdigest()


def install_source_frames(engine, overlay=None):
    """Link fresh engine's Frame objects to reviewed, side-aware contracts.

    New frames own no effects. Runtime loading receives only reviewed contract
    witness IDs; raw AS-SRL and official annotations stay offline.
    """
    from scvc02.teacher import Frame, Role, TYPE_PARENTS
    if hasattr(engine,'sl02_source_contracts'):
        raise ValueError('source frames require a fresh engine arm')
    # Sources can be disabled independently for a source attribution contrast.
    disabled=getattr(engine,'disabled',frozenset())
    if 'AS-SRL' in disabled or 'sl02-source-attest' in disabled or 'sources' in disabled:
        attestations, overlay_sha = {}, None
    else:
        attestations, overlay_sha = _read_attestations(overlay)
    active=defaultdict(list)
    new=0
    scoped_index=defaultdict(list)
    aliases=set()
    skipped=[]
    for spec in CONTRACTS:
        if any(not (t=='any' or t in TYPE_PARENTS) for slot in spec.slots for t in slot.types):
            raise ValueError(f'unknown type in {spec.identity}')
        if spec.reuse:
            # Preserve ownership, evidence and effects of the earlier frame.
            old=engine.frame_contract(spec.key)
            if old is None or {s.role for s in spec.slots}-{r.name for r in old.roles}:
                skipped.append(spec.identity)
                continue
            permitted=set(spec.forms).intersection(SAFE_REUSE_ALIASES.get(spec.key,()))
            additions=tuple(sorted(permitted-set(old.forms)))
            if additions:
                if old.effect is not None or old.key not in engine.frames_by_key:
                    raise ValueError('cannot alias effectful or dynamic frame')
                aliases.update((spec.key,form) for form in additions)
                previous_forms=old.forms
                old=replace(old, forms=(*previous_forms,*additions))
                engine.frames_by_key[old.key]=old
                for form in previous_forms:
                    bucket=engine.frames[form]
                    engine.frames[form]=[*(x for x in bucket if x.key!=old.key),old]
                for form in additions:
                    scoped_index[form[0]].append((form,old))
                engine.frame_contract.cache_clear()
            forms=set(spec.forms).intersection(old.forms)
            if not forms:
                skipped.append(spec.identity)
                continue
        else:
            if spec.key in engine.frames_by_key:
                raise ValueError('source frame collision: '+spec.key)
            frame=Frame(spec.key,spec.forms,tuple(Role(s.role,s.types,s.optional) for s in spec.slots),
                        (spec.identity,*attestations.get(spec.identity, ())),None)
            engine.frames_by_key[frame.key]=frame
            for form in spec.forms:
                scoped_index[form[0]].append((form,frame))
            forms=spec.forms
            new+=1
        for form in forms:
            active[(spec.key,form)].append(spec)
    engine.frame_contract.cache_clear()
    engine.sl02_source_contracts={key:tuple(specs) for key,specs in active.items()}
    engine.sl02_source_attestations=attestations
    engine.sl02_gated_aliases=frozenset(aliases)
    engine.sl02_source_anchor_index={char:tuple(sorted(items, key=lambda pair:(-len(pair[0]), pair[0], pair[1].key)))
                                    for char,items in scoped_index.items()}
    engine.sl02_source_receipt={'distinct_runtime_frames_created':new,'compatible_reuse_form_frame_pairs':len(active)-sum(
        len(c.forms) for c in CONTRACTS if not c.reuse),'unavailable_reuse_contracts':skipped,
        'gated_aliases':len(aliases),'attested_contracts':sum(bool(r) for r in attestations.values()),'overlay_sha256':overlay_sha}
    return engine.sl02_source_receipt


def source_anchors(engine,text,lo,hi):
    """Bounded source proposals, separate from legacy lexical boundary checks."""
    index=getattr(engine,'sl02_source_anchor_index',{})
    if not index or not 0<=lo<hi<=len(text):
        return ()
    return tuple((start,start+len(form),frame) for start in range(lo,hi)
                 for form,frame in index.get(text[start],()) if text.startswith(form,start,hi))


def _right_spans(spec,lo,hi,a,b):
    """Recognize bounded overt layouts, not slot fillers."""
    roles_left=[slot for slot in spec.slots if slot.side=='left']
    roles_right=[slot for slot in spec.slots if slot.side=='right']
    if len(roles_left)>1 and roles_left[1].optional:
        roles_left=roles_left[:1]  # dative marker alignment is handled below
    if bool(roles_left) != (lo<a) or bool(roles_right) != (b<hi):
        return
    fixed=tuple((slot.role,(lo,a)) for slot in roles_left)
    if len(roles_right)<=1:
        yield fixed+tuple((slot.role,(b,hi)) for slot in roles_right)
    elif len(roles_right)==2:
        # Each split is only a layout proposal. Type checks and parse support
        # are left to nominal/event suppliers in the actual role CSP.
        for mid in range(b+1,min(hi,b+13)):
            one,two=roles_right
            yield (*fixed,(one.role,(b,mid)),(two.role,(mid,hi)))


def source_layouts(engine,text,lo,hi,anchor_lo,anchor_hi,frame):
    table=getattr(engine,'sl02_source_contracts',{})
    if not 0<=lo<=anchor_lo<anchor_hi<=hi<=len(text) or hi-lo>100:
        return
    form=text[anchor_lo:anchor_hi]
    candidates=table.get((frame.key,form),())
    if not candidates or any(c in SEPARATORS for c in text[lo:hi]):
        return
    left,right=text[lo:anchor_lo],text[anchor_hi:hi]
    for spec in candidates:
        # Scope prefix must survive in the emitted composition. Unsupported
        # operator families are left to inherited proposers.
        if not select_contract(spec,form,left,right):
            continue
        if spec.reuse and frame.effect is not None and form not in frame.forms:
            continue
        a=anchor_lo
        if spec.grammar=='identity-marker' and form=='是':
            a-=1  # '就' is the explicit identity signal, outside noun phrase
            if text[max(lo,a-1):a]=='也':
                a-=1
        elif spec.grammar=='future-marker' and not form.startswith('将'):
            token=next(c for c in FUTURE_ENDINGS if left.endswith(c))
            a-=len(token)
        pre=next((x for x in ('并没有','还没有','没有','并未','未','不','没')
                  if left.endswith(x) and anchor_lo-len(x)>=lo),None)
        polarity=()
        if pre and a==anchor_lo:
            a-=len(pre)
            polarity=('negation',)
        aspect=text[anchor_hi:anchor_hi+1] if anchor_hi<hi and text[anchor_hi] in '了过着' else None
        b=anchor_hi+int(aspect is not None)
        evidence=(spec.identity,*getattr(engine,'sl02_source_attestations',{}).get(spec.identity,()))
        # A governed dative keeps provider and recipient as distinct roles.
        if spec.key=='provide' and lo<a and b<hi:
            for marker in ('给','向','为'):
                pivot=text.find(marker,lo+1,a-1)
                if pivot>=0:
                    yield LayoutHint('sl02-source-dative',(('agent',(lo,pivot)),('recipient',(pivot+1,a)),
                                      ('theme',(b,hi))),aspect,polarity,evidence)
        for slots in _right_spans(spec,lo,hi,a,b):
            yield LayoutHint('sl02-source-'+spec.grammar,slots,aspect,polarity,evidence)
