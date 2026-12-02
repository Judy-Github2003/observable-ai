"""Opt-in adapter for the exact SS02 archived interfaces (Python standard library).

The adapter retains the frozen graph validator, baseline weights, facts policy,
A/B generators and memory. It adds learnable sparse corrections to real role
search, clause retention, construction joins and final ranking. The inherited
inner pool is still bounded; its missing candidates remain a separate issue.
Only offline capture contains labelled *after-the-fact* training examples; this
module never receives gold. This is an executable integration starting point,
not a complete differentiable parser. No file/network/model writes.
"""
from collections import defaultdict
from contextvars import ContextVar
from functools import lru_cache
from math import isfinite
from scvc02.engine import canonical
from solver02.engine import GradedEngine
from solver02.construction import ConstructionAnalysis, ConstructionRecoveryAnalysis
from solver02.search import weighted_bind, role_grade, lexical_grade
from .features import role_features, graph_features
from .objectives import dot
from .params import canonical_digest


class LearnMixin:
    def __init__(self,*args,**kwargs):
        self.learn_spans=[]
        self.learn_cache={}
        super().__init__(*args,**kwargs)

    def _learn_features(self,graph,stage):
        k=(canonical(graph),stage)
        if k not in self.learn_cache:
            self.learn_cache[k]=graph_features(graph,self.engine.frame_contract,stage=stage,
                                                role_measure=role_grade,source_lookup=self.engine.verified_source)
        return self.learn_cache[k]

    def _learn_score(self,graph,stage):
        return dot(self._learn_features(graph,stage),self.engine.learned) if self.engine.learned else 0.

    def clause(self,lo,hi):
        self.learn_spans.append((lo,hi))
        try:
            result=super().clause(lo,hi)
            if self.engine.capture_local:
                self.engine._capture('span_retained',{'route':self.route,'span':[lo,hi],
                     'lane':self.lane,'ids':[canonical_digest(row.graph) for row in result]})
            return result
        finally:
            self.learn_spans.pop()

    def _retention_key(self,entry):
        base=super()._retention_key(entry)
        if 'graded-retention' in self.engine.disabled:return base
        ident, candidate=entry
        if not self.engine.capture_local and not (self.engine.learn_span and self.engine.learned):
            return base
        features=self._learn_features(candidate.graph,'span')
        delta=dot(features,self.engine.learned) if self.engine.learn_span and self.engine.learned else 0.
        if self.engine.capture_local:
            self.engine._capture('span_pool',{'route':self.route,'lane':self.lane,
                   'span':list(self.learn_spans[-1]) if self.learn_spans else None,
                   'id':canonical_digest(candidate.graph),'graph':candidate.graph,
                   'features':features,'offset':-base[0], 'score':-base[0]+delta})
        return (base[0]-delta,*base[1:])

    def _quality(self,candidate):
        base=super()._quality(candidate)
        return base+(self._learn_score(candidate.graph,'span') if self.engine.learn_join else 0.)

    def _solve_roles(self,frame,domains,construction,polarity,anchor):
        # Keep inherited structural restrictions, time/node caps and accounting.
        if ('weighted-binding' in self.engine.disabled or not self.engine.learn_role
                or not (self.engine.learned or self.engine.capture_local or self.engine.domain_observer)):
            return super()._solve_roles(frame,domains,construction,polarity,anchor)
        if any(i<0 or i>=len(frame.roles) for i in domains):
            self._graded['invalid_domain_roles']+=1;return ()
        structural={i:tuple(o for o in choices if self.role_ok(frame.roles[i],o.nominal))
                    for i,choices in domains.items()}
        if 'soft-role' in self.engine.disabled:
            structural={i:tuple(o for o in choices if frame.roles[i].accepts(o.nominal.graph))
                        for i,choices in structural.items()}
        rows=defaultdict(list);lookup={}
        for i,options in structural.items():
            for o in options:
                n=o.nominal;grade=role_grade(frame.roles[i],n.graph)[1];lex=lexical_grade(n)
                f=role_features(frame,frame.roles[i],n.graph,grade,lex,
                                source=self.engine.verified_source(frame,n.graph))
                base=self.weights['role']*grade+self.weights['lexical']*lex
                item={'score':base+dot(f,self.engine.learned)}
                if self.engine.capture_local or self.engine.domain_observer:
                    ident=canonical_digest({'graph':n.graph,'span':o.span,'features':f,'offset':base})
                    item.update(id=ident,graph=n.graph,span=o.span,features=f,offset=base)
                rows[i].append(item);lookup[i,id(o)]=item
        remaining=min(80,self.budget-self.used)
        if remaining<=0:self.exhausted=True;return ()
        outcome=weighted_bind(structural,lambda i,o:lookup[i,id(o)]['score'],max_nodes=remaining,top_k=16)
        self._graded.update(binding_calls=1,binding_expansions=outcome.expansions,
                           structural_rejections=outcome.structural_rejections,
                           unvisited_frontier=outcome.frontier)
        for _ in range(outcome.expansions):self.tick('weighted_binding')
        if outcome.limits:
            self._graded['binding_limited']+=1
            self._limit(anchor,outcome.limits[0],outcome.frontier,
                        frontier_upper_bound=outcome.frontier_upper_bound,omitted_count_known=False)
            if self.used>=self.budget:self.exhausted=True
        self.note('learning_weighted_binding',span=anchor,predicate=frame.key,construction=construction,
                  expansions=outcome.expansions,result=len(outcome.assignments),limits=outcome.limits)
        if self.engine.domain_observer:
            layout={'route':self.route,'lane':self.lane,'anchor':list(anchor),'predicate':frame.key,
                    'construction':construction,'domains':{
                      frame.roles[i].name:list({opt['id']:opt for opt in opts}.values()) for i,opts in rows.items()},
                    'search_limited':bool(outcome.limits),
                    'selected_assignments':[{frame.roles[i].name:lookup[i,id(a[i])]['id']
                                             for i in a} for a in outcome.assignments]}
            self.engine.domain_observer(layout)
        if self.engine.capture_local:
            for i,opts in rows.items():
                distinct={o['id']:o for o in opts}
                self.engine._capture('role_domains',{'route':self.route,'lane':self.lane,
                    'anchor':list(anchor),'predicate':frame.key,'role':frame.roles[i].name,
                    'construction':construction,'choices':list(distinct.values()),
                    'selected_ids':sorted({lookup[i,id(a[i])]['id'] for a in outcome.assignments if i in a}),
                    'search_limited':bool(outcome.limits)})
        return tuple({i:a[i].nominal for i in domains} for a in outcome.assignments)

class LearnAnalysis(LearnMixin,ConstructionAnalysis):pass
class LearnRecoveryAnalysis(LearnMixin,ConstructionRecoveryAnalysis):pass


class LearningEngine(GradedEngine):
    """New research arm. Zero deltas preserve inherited selection, subject to replay test."""
    def __init__(self,*args,learned=None,source_registry=None,capture=False,capture_cap=4000,
                 capture_local=None,capture_roots=False,domain_observer=None,knowledge=False,
                 learn_role=True,learn_span=True,learn_join=True,learn_root=True,**kwargs):
        if kwargs.pop('mode','hybrid')!='hybrid':raise ValueError('prototype expects hybrid mode')
        super().__init__(*args,mode='hybrid',**kwargs)
        self.learned=dict(learned or {})
        if any(not isinstance(v,(float,int)) or not isfinite(v) for v in self.learned.values()):
            raise ValueError('invalid learned weights')
        self.source_registry=dict(source_registry or {}) # reviewed exact sense ID -> source identity
        self.capture=capture;self.capture_cap=capture_cap
        self.capture_local=capture if capture_local is None else capture_local
        self.capture_roots=capture_roots
        self.domain_observer=domain_observer
        if capture_cap<1:raise ValueError('capture cap')
        self.learn_role=learn_role;self.learn_span=learn_span;self.learn_join=learn_join;self.learn_root=learn_root
        self.analysis_type=LearnAnalysis;self.recovery_type=LearnRecoveryAnalysis
        self._learn_request=ContextVar('sl01_capture',default=None)
        self._observe_sense = lru_cache(maxsize=8192)(self._source_for_identity)
        if knowledge:
            self.install_knowledge()

    def _work(self, args, forest):
        if self.capture_roots:
            args=(*args[:-1],True)
        return super()._work(args,forest)

    def _record_recovery(self,works,surface,budget,context,trace,diagnostic,beam,forest):
        return super()._record_recovery(works,surface,budget,context,trace,
                                        diagnostic or self.capture_roots,beam,forest)

    def install_knowledge(self):
        from .contracts import attach
        attach(self)

    def _source_for_identity(self,surface,sense):
        if not self.sources:
            return None
        for item in self.source_lexemes(surface):
            if item.key != sense:
                continue
            namespace=getattr(item.value,'namespace',None)
            if namespace in {'HowNet KDML','COW-1.1'}:
                return namespace
        return None

    def verified_source(self,frame,graph):
        # Do not infer provenance from a spelling or arbitrary evidence prefix.
        sense=graph.get('sense')
        if not sense:
            return None
        return self.source_registry.get(sense) or self._observe_sense(graph.get('name',''),sense)

    def _capture(self,kind,row):
        bucket=self._learn_request.get()
        if bucket is None:return
        if bucket['count']>=self.capture_cap:
            bucket['omitted']+=1;return
        bucket[kind].append(row);bucket['count']+=1

    def _interpret(self,collected,works,verbose):
        rows=super()._interpret(collected,works,verbose)
        if not (self.capture or verbose or (self.learn_root and self.learned)):
            return rows
        for row in rows:
            f=graph_features(row['graph'],self.frame_contract,stage='root',role_measure=role_grade,
                             source_lookup=self.verified_source)
            base=row['score'];row['sl01_offset']=base;row['sl01_features']=f
            row['sl01_delta']=dot(f,self.learned) if self.learn_root else 0.
            row['score']=base+row['sl01_delta']
        return sorted(rows,key=lambda r:(-r['score'],r['candidate_id']))

    def parse(self,*args,**kwargs):
        bucket={'role_domains':[],'span_pool':[],'span_retained':[],'count':0,'omitted':0}
        token=self._learn_request.set(bucket)
        try:
            result=super().parse(*args,**kwargs)
            if self.capture:result['sl01_capture']=bucket
            return result
        finally:self._learn_request.reset(token)
