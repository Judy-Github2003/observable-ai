"""Codex, 2026-12-03. Read the live E3 or FR01 nominal and frame registries."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

from lex_assets import Lexicon, filehash, live_base, save


def observe(build, profile):
    frozen = build/"semantic-learning-02/private/release-E3"
    fr01 = build/"fda-repair-01"
    evaluated = fr01/"private/history-b/app"
    app = frozen/"app" if profile=="E3" else evaluated
    if profile=="FR01":
        evidence = json.loads((fr01/"worktree/research/fda-repair-01/evidence/PATCH_FREEZE.json").read_bytes())
        for name,digest in evidence["code_sha256"].items():
            rel = "sl02/"+Path(name).name
            if filehash(app/rel)!=digest:
                raise ValueError("FR01 tested patch and active registry files differ")
    sys.path.insert(0,str(app))
    engine = live_base(build)
    try:
        from sl02.live import extend
        extend(engine,nominal=True,predicates=True,commitment=True,layouts=True,
               source_overlay=frozen/"data/source_overlay.json")
        with Lexicon(engine=engine) as lex:
            native = Counter(item.category for rows in engine.lexicon.values() for item in rows)
            local = Counter()
            mapped = 0
            words = set()
            sense_ids = set()
            for form in engine.lexicon:
                sources = [item for item in lex.lookup(form)
                           if item["source"]=="E3-FROZEN" and not item["sense_id"].startswith("frame:")]
                for item in sources:
                    label = item["pos"]
                    words.add(form)
                    sense_ids.add(item["sense_id"])
                    local[label] += 1
                    mapped += label!="X"
            release_digest = hashlib.sha256()
            for item in sorted(sense_ids):
                release_digest.update(item.encode("utf8") + b"\n")
            return {
                "profile":profile,"live_distinct_forms":len(engine.lexicon),"live_class_senses":sum(native.values()),
                "active_frame_forms":len(engine.frames),"active_frames":len(engine.frames_by_key),
                "native_local_classes":dict(native),"view_mapped_pos_hypotheses":dict(local),
                "live_forms_represented":len(words),"mapped_non_x_hypotheses":mapped,
                "native_ids_represented":len(sense_ids),"candidate_identity_set_sha256":release_digest.hexdigest(),
                "actual_pos_lexical_query_statistics":lex.statistics,
                "registry_sha256":filehash(app/"sl02/registry.py"),
                "nominal_lexical_sha256":filehash(app/"sl02/nominal_lexical.py"),
                "source_policy":"frozen adapters.load_engine and sl02.live.extend; immutable SQLite sources",
            }
    finally:
        engine.sources.close()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--build",type=Path,required=True)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--profile",choices=("E3","FR01"),required=True)
    args=cli.parse_args()
    summary=observe(args.build,args.profile)
    save(args.out,summary)
    print(json.dumps(summary,ensure_ascii=False))
