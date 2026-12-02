"""Codex, 2026-12-02. Anchored local event proposals over the existing SL01 solver."""
from dataclasses import replace
from hashlib import sha256
import json
from . import source_role_repair

# Codex, 2026-12-02. FR01 verifies overt sources and replaces unsupported
# splits only when there is an independently grounded whole theme.


GRAMMAR = 'OA:SL02:GRAMMAR:'
CLAUSE_BARRIERS = frozenset('，；：。！？“”')
PROP_TYPES = frozenset(('event','proposition'))
STRUCTURED_ROLES = frozenset(('content','message','reason','action','condition','result'))


def event_weights(candidate, frame, layout, slots):
    """Features reflect the local interpretation, with no reference-derived identity."""
    result={f'sl02/layout/{layout}':1.,f'sl02/frame-layout/{frame.key}/{layout}':1.}
    for role,value in candidate.graph.get('roles',{}).items():
        typ=value.get('type',value.get('kind','unknown'))
        result[f'sl02/role-type/{role}/{typ}']=1.
        result[f'sl02/frame-role-type/{frame.key}/{role}/{typ}']=1.
        if value.get('modifiers'):
            result[f'sl02/role-complex/{role}/modified']=1.
        if value.get('quantity') is not None:
            result[f'sl02/role-complex/{role}/quantity']=1.
        if value.get('sense'):
            result[f'sl02/role-grounding/{role}']=1.
    result['sl02/missing-role']=float(len(candidate.graph.get('missing_roles',())))
    result['sl02/span-exact-slots']=float(len(slots))/max(1.,len(frame.roles))
    return result


def identity(graph):
    return sha256(json.dumps(graph,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:24]


def _overt(left, right):
    return left < right and right-left <= 56


class LocalEvents:
    """Run small typed layouts on cached noun and event spans in both proposal routes."""

    def _sl02_domain(self, role, span):
        from scvc02.engine import Nominal
        from solver01.constraints import RoleChoice
        lo,hi=span
        values=[nom for nom in self.nominal(lo,hi) if role.accepts(nom.graph)]
        # A clausal daughter is a citation, content or event, never an assertion
        # licensed separately at this local composition boundary.
        if (PROP_TYPES.intersection(role.types) and role.name in STRUCTURED_ROLES
                and hi-lo>=3 and not self.exhausted and self._has_local_anchor(lo,hi)):
            for child in self.clause(lo,hi)[:4]:
                if child.complete and role.accepts(child.graph):
                    values.append(Nominal(child.graph,child.score,child.evidence,not child.uncertain))
        return tuple(RoleChoice(candidate,span) for candidate in values[:8])

    def _has_local_anchor(self,lo,hi):
        if self.frame_anchors(lo,hi):
            return True
        if not self.engine.sl02_source_layouts:
            return False
        from .source_frames import source_anchors, source_layouts
        return any(next(source_layouts(self.engine,self.text,lo,hi,a,b,frame),None) is not None
                   for a,b,frame in source_anchors(self.engine,self.text,lo,hi))

    def _emit_layout(self, frame, lo, hi, start, stop, layout, slots, aspect, polarity=(), evidence=()):
        indexes={role.name:i for i,role in enumerate(frame.roles)}
        if len(set(name for name,_ in slots))!=len(slots) or any(name not in indexes for name,_ in slots):
            return
        if not {role.name for role in frame.roles if not role.optional}.issubset(name for name,_ in slots):
            return
        if any(not lo<=a<b<=hi or not (b<=start or stop<=a) for _,(a,b) in slots):
            return
        if not self.tick('sl02_layout'):
            return
        domains={indexes[name]:self._sl02_domain(frame.roles[indexes[name]],span) for name,span in slots}
        if layout == source_role_repair.OVERT:
            # Generic fallback entities are insufficient evidence for a new
            # explicit source construction. The normal hard slot types apply.
            for name in ('agent', 'source', 'theme'):
                i = indexes[name]
                domains[i] = tuple(choice for choice in domains[i]
                                   if source_role_repair.trusted_entity(choice.nominal))
        obs=getattr(self,'fda',None)
        if obs:
            obs.event('sl02_layout','PROPOSE','ANCHOR_SLOTS',
                      {'frame':frame.key,'layout':layout,'anchor':[start,stop],'slots':slots,
                       'typed_counts':{frame.roles[i].name:len(rows) for i,rows in domains.items()}}
                      if obs.full else None,self,(lo,hi))
        if not domains or not all(domains.values()):
            return
        for binding in self._solve_roles(frame,domains,layout,polarity,(start,stop))[:6]:
            candidate=self.finish(frame,binding,layout,aspect,polarity,(start,stop))
            if candidate is None:
                continue
            features=event_weights(candidate,frame,layout,slots)
            options=self.engine.sl02_event_weights
            adjustment=sum(options.get(key,0.)*value for key,value in features.items()) if options else 0.
            if obs:
                obs.event('sl02_event','COMPOSE','LOCAL_EVENT',
                          {'id':identity(candidate.graph),'graph':candidate.graph,'frame':frame.key,
                           'anchor':[start,stop],'slots':slots,'layout':layout,'base':candidate.score,
                           'features':features,'offset':candidate.score,'weight_delta':adjustment}
                          if obs.full else None,self,(lo,hi))
            yield replace(candidate,score=candidate.score+adjustment,
                          evidence=tuple(dict.fromkeys((*candidate.evidence,*evidence,GRAMMAR+layout))))

    def _sl02_svo_layouts(self, lo, hi, start, end, frame):
        names=tuple(role.name for role in frame.roles)
        if len(names)<2 or not lo<start<end<=hi:
            return
        if (not frame.key.startswith('sl02-') and frame.key not in self.engine.sl02_composed_frames):
            return
        if any(c in CLAUSE_BARRIERS for c in self.text[lo:hi]):
            return
        # Existing parser owns open topic/ellipsis; this path adds overt slot
        # compositions and clausal daughters with stable role identities.
        post=end+int(self.text[end:end+1]=='了')
        aspect='了' if post>end else None
        if len(names)==2 or all(role.optional for role in frame.roles[2:]):
            if _overt(lo,start) and _overt(post,hi):
                yield 'sl02-svo',((names[0],(lo,start)),(names[1],(post,hi))),aspect
            if post==hi:
                for marker,order,shape in (('把',(0,1),'disposal'),('被',(1,0),'passive')):
                    for pos in self.top_pivots(lo,start,marker):
                        if _overt(lo,pos) and _overt(pos+1,start):
                            yield shape,((names[order[0]],(lo,pos)),(names[order[1]],(pos+1,start))),aspect
        if len(names)>=3 and names[2] in ('recipient','destination','beneficiary') and _overt(lo,start):
            for pos in self.top_pivots(post,hi,'给'):
                if _overt(post,pos) and _overt(pos+1,hi):
                    slots=((names[0],(lo,start)),(names[1],(post,pos)),(names[2],(pos+1,hi)))
                    yield 'sl02-dative',slots,aspect

    def _sl02_events(self,lo,hi):
        if self.exhausted or hi-lo<3 or hi-lo>100 or self.lane!='primary':
            return
        anchors=self.frame_anchors(lo,hi)
        if self.engine.sl02_source_layouts:
            from .source_frames import source_anchors,source_layouts
            anchors=tuple(dict.fromkeys((*anchors,*source_anchors(self.engine,self.text,lo,hi))))
        attempted=0
        offered=[]
        for begin,end,frame in anchors:
            if self.engine.sl02_source_layouts:
                for hint in source_layouts(self.engine,self.text,lo,hi,begin,end,frame):
                    offered.append((begin,end,frame,hint.key,hint.slots,hint.aspect,hint.polarity,hint.evidence))
            if not frame.key.startswith('sl02-src:') and (self.engine.sl02_generic_layouts or frame.key.startswith('sl02-')):
                for layout,slots,aspect in self._sl02_svo_layouts(lo,hi,begin,end,frame):
                    offered.append((begin,end,frame,layout,slots,aspect,(),()))
        # Keep untouched budget available for the inherited source of candidates.
        work_floor=self.used
        for begin,end,frame,layout,slots,aspect,polarity,evidence in offered:
            if self.exhausted or attempted>=16 or self.used-work_floor>=max(24,self.budget//5):
                obs=getattr(self,'fda',None)
                if obs:
                    obs.event('sl02_layout','PRUNE','SL02_LAYOUT_WORK_LIMIT',
                              {'omitted':len(offered)-attempted,'effective_budget':self.budget}
                              if obs.full else None,self,(lo,hi),count=len(offered)-attempted)
                    obs.recorder.mark_limit('sl02_layout')
                break
            attempted+=1
            yield from self._emit_layout(frame,lo,hi,begin,end,layout,slots,aspect,polarity,evidence)

    def finish(self,frame,bindings,construction,aspect,polarity,anchor):
        form=self.text[anchor[0]:anchor[1]]
        guarded=frame.key.startswith('sl02-src:') or (frame.key,form) in getattr(self.engine,'sl02_gated_aliases',())
        if guarded and not construction.startswith('sl02-source-'):
            obs=getattr(self,'fda',None)
            if obs:
                obs.event('sl02_layout','REJECT','SOURCE_SCOPE_UNLICENSED',
                          {'frame':frame.key,'construction':construction,'anchor':anchor} if obs.full else None,self,anchor)
            return None
        return super().finish(frame,bindings,construction,aspect,polarity,anchor)

    def _solve_roles(self,frame,domains,construction,polarity,anchor):
        replacement = source_role_repair.unsplit_theme(self, frame, domains, construction, anchor)
        if replacement is not None:
            observer = getattr(self, 'fda', None)
            if observer:
                observer.event('sl02_layout', 'PROPOSE', 'FR01_WHOLE_THEME',
                               {'frame':frame.key, 'anchor':anchor,
                                'span':replacement[1][0].span, 'original_layout':construction}
                               if observer.full else None, self, replacement[1][0].span)
            domains = replacement
        return super()._solve_roles(frame,domains,construction,polarity,anchor)

    def _fr01_overt_source_events(self,lo,hi):
        if self.exhausted or self.lane != 'primary' or hi-lo > 100:
            return
        if not any(marker in self.text[lo:hi] for marker in ('从', '向')):
            return
        for start, stop, frame in self.frame_anchors(lo,hi):
            for layout in source_role_repair.source_layouts(self,lo,hi,start,stop,frame):
                yield from self._emit_layout(frame,lo,hi,start,stop,source_role_repair.OVERT,
                                             layout.slots,layout.aspect,layout.polarity,
                                             (source_role_repair.PREFIX+'overt-source',))

    def chart(self,lo,hi):
        yield from self._sl02_events(lo,hi)
        yield from super().chart(lo,hi)

    def constraint(self,lo,hi):
        yield from self._fr01_overt_source_events(lo,hi)
        yield from self._sl02_events(lo,hi)
        yield from super().constraint(lo,hi)
