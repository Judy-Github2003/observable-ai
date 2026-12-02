"""Offline native occurrence audit and reviewed frame-specific role projections.
AS-SRL positions are 1-based inclusive. Runtime never imports this module.
"""
from dataclasses import dataclass
from collections import Counter
import hashlib, json

@dataclass(frozen=True)
class Mapping:
    source: str
    form: str
    native_sense: str | None
    frame: str
    roles: tuple[tuple[str,str], ...]
    evidence: str
    review: str
    def __post_init__(self):
        if not all((self.source,self.form,self.frame,self.evidence,self.review)) or len(dict(self.roles)) != len(self.roles):
            raise ValueError('mapping must be reviewed, source-scoped and unambiguous per role')

def aligned(text, position, surface):
    if not isinstance(position,(list,tuple)) or len(position)!=2 or any(type(x) is not int for x in position): return None
    a,b=position
    return (a-1,b) if 1<=a<=b<=len(text) and text[a-1:b]==surface else None

def project(text, occurrence, mappings, *, source='AS-SRL/CPB1.0', split='train'):
    if split not in ('train','dev','test'): raise ValueError('native split required')
    form=occurrence['pred']; anchor=aligned(text,occurrence.get('position'),form)
    sense=next((occurrence.get(k) for k in ('frame_id','sense','frame') if occurrence.get(k) is not None),None)
    sense=str(sense) if sense is not None else None
    matches=[m for m in mappings if m.source==source and m.form==form and m.native_sense==sense]
    tally=Counter(occurrences=1)
    tally['anchor_aligned']+=anchor is not None
    tally['mapped_form']+=bool(matches)
    # Retain alternatives. No ARG0=agent global mapping; no guessed native sense.
    out=[]
    for m in matches:
        roles=dict(m.roles); projected=[]; unresolved=[]
        for arg in occurrence.get('arguments',()):
            span=aligned(text,arg.get('position'),arg.get('value'))
            if span is None or arg.get('role') not in roles:
                unresolved.append(arg.get('role')); continue
            projected.append({'native_role':arg['role'],'role':roles[arg['role']],'span':span})
        if anchor is not None:
            out.append({'predicate':m.frame,'anchor':anchor,'roles':projected,'unmapped_roles':unresolved,
                        'evidence':m.evidence,'review':m.review,'source':source,'split':split})
    tally['native_arguments']=len(occurrence.get('arguments',()))
    tally['aligned_arguments']=sum(aligned(text,a.get('position'),a.get('value')) is not None for a in occurrence.get('arguments',()))
    tally['projection_alternatives']=len(out)
    return dict(tally),out

def occurrence_id(source, split, row_id, occurrence_index):
    return hashlib.sha256(json.dumps([source,split,row_id,occurrence_index],ensure_ascii=False).encode()).hexdigest()
