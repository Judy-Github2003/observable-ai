"""Codex, 2026-12-02. Explicit semantic learning research CLI."""
from argparse import ArgumentParser, BooleanOptionalAction
from json import dumps, loads
from pathlib import Path

from solver01.engine import SolverEngine
from .live import LearningEngine
from .params import SparseAdaGrad


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("text",nargs="+")
    p.add_argument("--checkpoint",type=Path)
    p.add_argument("--knowledge",action=BooleanOptionalAction,default=None)
    p.add_argument("--strict",action="store_true")
    p.add_argument("--route",choices=("a","b","joint"),default="b")
    p.add_argument("--budget",type=int,default=2048)
    p.add_argument("--disable-learn",choices=("role","span","join","root"),action="append",default=[])
    p.add_argument("--disable",action="append",default=[])
    for name in ("source","overlay","context-overlay"):
        p.add_argument("--"+name,type=Path)
    p.add_argument("--trace",action="store_true")
    args=p.parse_args()
    asset_options={"source_path":args.source,"overlay":args.overlay,"context_overlay":args.context_overlay,
                   "disabled":tuple(args.disable)}
    if args.strict:
        engine=SolverEngine(**asset_options)
    else:
        frozen=Path(__file__).with_name("release_weights.json")
        checkpoint=args.checkpoint or (frozen if frozen.is_file() else None)
        knowledge=bool(checkpoint) if args.knowledge is None else args.knowledge
        weights=SparseAdaGrad.restore(loads(checkpoint.read_bytes())).weights if checkpoint else {}
        engine=LearningEngine(**asset_options,learned=weights,knowledge=knowledge,
                              **{"learn_"+stage:stage not in args.disable_learn for stage in ("role","span","join","root")})
    try:
        session=engine.session(args.route,args.budget)
        for text in args.text:
            result=session.turn(text,trace=args.trace)
            print(dumps(result,ensure_ascii=False))
    finally:
        if engine.sources:
            engine.sources.close()


if __name__=="__main__":
    main()
