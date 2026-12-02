"""Codex, 2026-12-02. Read-only command line for frozen SL02 research candidates."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from .runtime import ARMS, deny_network,load_json,open_engine,verify_environment


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--fda',type=Path,required=True)
    p.add_argument('--route',choices=('a','b','joint'),default='b')
    p.add_argument('--budget',type=int,default=2048)
    p.add_argument('--arm',choices=ARMS,default='ABCD')
    for option in ('source','overlay','context-overlay','source-overlay','weights'):
        p.add_argument('--'+option,type=Path)
    p.add_argument('--observation',choices=('off','counters','full'),default='off')
    p.add_argument('--session',action='store_true')
    p.add_argument('turns',nargs='*')
    a=p.parse_args()
    sockets=deny_network()
    frozen,assets,version=verify_environment(a.fda,a.source,a.overlay,a.context_overlay)
    from fda.core import RunContext,digest
    from adapters.live import observe
    from tools.run_live import projection,portable_detail
    params=load_json(a.weights) if a.weights else {}
    text=a.turns or [line.rstrip('\n') for line in sys.stdin if line.strip()]
    with open_engine(frozen,arm=ARMS[a.arm],source=a.source,overlay=a.overlay,context_overlay=a.context_overlay,
                     source_overlay=a.source_overlay,event_weights=params.get('event_weights'),
                     root_weights=params.get('root_weights'),role_weights=params.get('role_weights')) as engine:
        context=RunContext(digest(text),version,assets,{'budget':a.budget,'arm':a.arm},route=a.route)
        results=[]
        with observe(engine,context,a.observation,2000) as trace:
            session=engine.session(a.route,a.budget) if a.session else None
            for turn in text:
                result=session.turn(turn,trace=True) if session else engine.parse(turn,a.route,a.budget,trace=True,diagnostic=True)
                results.append(projection(result))
    print(json.dumps(portable_detail({'results':results,'trace':trace.receipt() if a.observation!='off' else None,
        'socket_attempts':sockets,'verified_world_writes':sum(bool((r.get('state') or {}).get('verified_world_write')) for r in results),
        'external_actions':sum(bool((r.get('state') or {}).get('external_action')) for r in results)}),
        ensure_ascii=False,allow_nan=False))


if __name__=='__main__':
    main()
