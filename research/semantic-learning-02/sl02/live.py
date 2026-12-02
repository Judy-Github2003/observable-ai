"""Codex, 2026-12-02. Compose SL02 research arms on the frozen FDA/SL01 engine."""
from dataclasses import replace
from math import isfinite
from .registry import ALIASES, FRAMES, PREFIX
from .events import LocalEvents


DEFAULT_COMPOSED_FRAME_KEYS = frozenset({
    'ask-content','believe','contains','give','know','place','prevent','promise',
    'receive','request','return','say','send','tell','transfer','want',
})


def _install_teacher_frames(engine):
    from scvc02.teacher import Frame, Role
    for key,forms in ALIASES.items():
        old=engine.frames_by_key[key]
        new=replace(old,forms=tuple(dict.fromkeys((*old.forms,*forms))))
        engine.frames_by_key[key]=new
        for form in new.forms:
            engine.frames[form]=[frame for frame in engine.frames[form] if frame.key!=key]+[new]
    for key,forms,roles in FRAMES:
        frame=Frame(key,forms,tuple(Role(name,types,optional) for name,types,optional in roles),
                    (PREFIX+'FRAME:'+key,),None)
        if key in engine.frames_by_key:
            raise ValueError('frame ID collision: '+key)
        engine.frames_by_key[key]=frame
        for form in forms:
            engine.frames[form].append(frame)
    engine.frame_contract.cache_clear()


def extend(engine, *, nominal=False, predicates=False, commitment=False, layouts=False,
           nominal_cap=12, event_weights=None, source_overlay=None):
    if not any((nominal,predicates,commitment,layouts)):
        return engine
    if not hasattr(engine,'fda_work_type'):
        raise ValueError('Use FDA instrumented engine')
    if getattr(engine,'_sl02_extended',False):
        raise ValueError('Construct a fresh engine per arm')
    from adapters.live import ObservedWork
    mixins=[]
    if nominal:
        from .nominal import NominalWork, install_nominals
        install_nominals(engine,cap=nominal_cap)
        mixins.append(NominalWork)
    engine.sl02_source_layouts=False
    if predicates:
        _install_teacher_frames(engine)
        from .source_frames import install_source_frames
        install_source_frames(engine,overlay=source_overlay)
        engine.sl02_source_layouts=True
    engine.sl02_composed_frames=DEFAULT_COMPOSED_FRAME_KEYS if layouts else frozenset()
    engine.sl02_generic_layouts=layouts
    engine.sl02_event_weights=dict(event_weights or {})
    if any(type(key)!=str or not isfinite(value) for key,value in engine.sl02_event_weights.items()):
        raise ValueError('Invalid explicit local event weights')
    if predicates or layouts:
        mixins.append(LocalEvents)
    if mixins:
        engine.analysis_type=type('SL02Chart',(*mixins,engine.analysis_type),{})
        engine.fda_work_type=type('SL02ObservedChart',(ObservedWork,engine.analysis_type),{})
        recovery=engine.recovery_type
        if recovery.__bases__[0] is ObservedWork:
            engine.recovery_type=type('SL02ObservedRecovery',(ObservedWork,*mixins,recovery.__bases__[1]),{})
        else:
            engine.recovery_type=type('SL02Recovery',(*mixins,recovery),{})
    if commitment:
        from .dialogue_live import install_commitment
        install_commitment(engine)
    engine._sl02_extended=True
    return engine
