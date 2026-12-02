"""Codex, 2026-12-02. Label-free research runtime with exact frozen dependency checks."""
from collections import Counter
from contextlib import contextmanager
from hashlib import file_digest
from itertools import combinations
from pathlib import Path
import json
import sys


ARMS={'stock':'',**{''.join(letters):''.join(letters) for size in range(1,5)
                   for letters in combinations('ABCD',size)}}


def checksum(path):
    with Path(path).open('rb') as fp:
        return file_digest(fp,'sha256').hexdigest()


def load_json(path):
    return json.loads(Path(path).read_bytes())


def deny_network():
    counts=Counter()
    def check(event,_):
        if event.startswith('socket.'):
            counts[event]+=1
            raise RuntimeError('This research runtime forbids socket use')
    sys.addaudithook(check)
    return counts


def connect_fda(path):
    fda=Path(path).resolve(strict=True)
    task=fda/'fda-task'
    if not (task/'fda/core.py').is_file():
        raise FileNotFoundError(task/'fda/core.py')
    if str(task) not in sys.path:
        sys.path.insert(0,str(task))
    return fda/'frozen'


def verify_environment(fda, source=None, overlay=None, context_overlay=None):
    frozen=connect_fda(fda)
    pins=load_json(frozen/'FROZEN_REPLAY.json')
    for name,expected in pins['runtime_blob_sha256'].items():
        if checksum(frozen/name)!=expected:
            raise ValueError('Frozen runtime SHA mismatch: '+name)
    if checksum(frozen/'checkpoint.json')!=pins['checkpoint_sha256']:
        raise ValueError('Frozen W1 checkpoint SHA mismatch')
    observed={}
    for name,path in (('source',source),('overlay',overlay),('context_overlay',context_overlay)):
        if path is not None:
            observed[name]=checksum(path)
            if observed[name]!=pins['assets'][name]:
                raise ValueError('Frozen source asset SHA mismatch: '+name)
    return frozen,{**observed,'w1':pins['checkpoint_sha256']},pins['runtime_commit']


@contextmanager
def open_engine(frozen, *, arm, source=None, overlay=None, context_overlay=None,
                knowledge=True, event_weights=None, root_weights=None, role_weights=None, source_overlay=None,
                nominal_cap=12):
    from adapters.live import load_engine
    if any(flag not in 'ABCD' for flag in arm) or len(set(arm))!=len(arm):
        raise ValueError('Invalid semantic arm')
    engine=load_engine(frozen/'research',checkpoint=frozen/'checkpoint.json',source=source,
                       overlay=overlay,context_overlay=context_overlay,knowledge=knowledge)
    try:
        if engine.sources:
            for connection in (engine.sources.parent,engine.sources.overlay):
                if connection is not None and connection.execute('PRAGMA query_only').fetchone()[0]!=1:
                    raise RuntimeError('Research source connection must be read-only')
        if root_weights or role_weights:
            engine.learned.update({**(root_weights or {}), **(role_weights or {})})
        if arm:
            from .live import extend
            extend(engine,nominal='A' in arm,predicates='B' in arm,commitment='D' in arm,layouts='C' in arm,
                   event_weights=event_weights,source_overlay=source_overlay,nominal_cap=nominal_cap)
        yield engine
    finally:
        if engine.sources:
            engine.sources.close()
