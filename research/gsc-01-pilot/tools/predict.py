"""Separate-process predictor for GSC-01-PILOT (A-GSC, B-GSC, C-GSC, A-L0, A-L5).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: run student or baseline predictions in an isolated process that reads
ONLY input JSONL (never reference answers), installs a strict Python socket
audit hook prohibiting network calls, and writes gzipped JSONL + receipt JSON.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

# Install hard network prohibition audit hook BEFORE loading runtime modules.
_NETWORK_ATTEMPTS = []


def _deny_socket(event, _args):
    if event.startswith("socket."):
        _NETWORK_ATTEMPTS.append(event)
        raise RuntimeError(f"Prohibited network event in student prediction process: {event}")


sys.addaudithook(_deny_socket)

from gsc01.adapter import open_gsc_environment  # noqa: E402
from gsc01.runtime import predict as gsc_predict  # noqa: E402
from sse02.runtime import predict as sse02_predict  # noqa: E402


def sha256_file(path):
    with Path(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def run_predict(args):
    started = perf_counter()
    counts = Counter()
    compat_counts = Counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists() and not args.overwrite:
        raise FileExistsError(f"output already exists (use --overwrite to replace): {args.out}")

    gold_pos_by_id = {}
    if args.arm == "C":
        if not args.pos_reference:
            raise ValueError("diagnostic arm C requires --pos-reference")
        with args.pos_reference.open("r", encoding="utf-8-sig") as pf:
            for line in pf:
                if not line.strip():
                    continue
                r = json.loads(line)
                gold_pos_by_id[r["id"]] = r["pos"]

    disabled = tuple(x for x in (args.disabled_rules or "").split(",") if x)

    with open_gsc_environment(
        args.build,
        portable=args.portable,
        lex_index=args.lex_index,
        pos_model=args.pos_model,
        valency=args.valency,
        seg_weights=args.seg_weights,
    ) as env:
        mode = "wt" if args.overwrite else "xt"
        with args.input.open("r", encoding="utf-8-sig") as src, gzip.open(
            args.out, mode, encoding="utf-8", compresslevel=3
        ) as dst:
            n_cases = 0
            for line in src:
                if not line.strip():
                    continue
                row = json.loads(line)
                if args.limit and n_cases >= args.limit:
                    break
                # Enforce strict separated input schema on student arms!
                if args.arm == "B":
                    if not {"id", "text"} <= set(row):
                        raise ValueError("input row missing id/text")
                    payload = {"id": row["id"], "text": row["text"]}
                elif args.arm == "A":
                    if set(row) != {"id", "text", "tokens"}:
                        raise ValueError(f"student arm A input has unexpected fields: {sorted(row)}")
                    payload = row
                else:
                    # Diagnostic arm C only
                    payload = {"id": row["id"], "text": row["text"], "tokens": row["tokens"],
                               "pos": gold_pos_by_id[row["id"]]}

                if args.system == "gsc":
                    res = gsc_predict(
                        payload, env,
                        arm=args.arm,
                        budget=args.budget,
                        width=args.width,
                        top_k=args.top_k,
                        disabled_rules=disabled,
                        compat=not args.no_compat,
                        observe=args.observe,
                    )
                    counts[res["admission"]["gsc_structural_verdict"]] += 1
                    compat_counts[res["license_status"]["status"]] += 1
                elif args.system == "l0":
                    res = sse02_predict(payload, env.sse, arm=args.arm, profile="L0", observe=args.observe)
                    counts[res["admission"]["status"]] += 1
                elif args.system == "l5":
                    res = sse02_predict(payload, env.sse, arm=args.arm, profile="L5", observe=args.observe)
                    counts[res["admission"]["status"]] += 1
                else:
                    raise ValueError(f"unknown system: {args.system}")

                dst.write(json.dumps(res, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
                n_cases += 1

        if _NETWORK_ATTEMPTS or env.meta.get("network_attempts"):
            raise RuntimeError("network attempt detected during prediction")

        receipt = {
            "system": args.system,
            "arm": args.arm,
            "student_arm": args.arm in {"A", "B"},
            "cases": n_cases,
            "decisions": dict(counts),
            "license_status_counts": dict(compat_counts) if args.system == "gsc" else None,
            "budget": args.budget if args.system == "gsc" else None,
            "width": args.width if args.system == "gsc" else None,
            "top_k": args.top_k if args.system == "gsc" else None,
            "compat_enabled": (not args.no_compat) if args.system == "gsc" else None,
            "observed": args.observe,
            "portable": args.portable,
            "disabled_rules": list(disabled),
            "elapsed_seconds": round(perf_counter() - started, 4),
            "input_sha256": sha256_file(args.input),
            "prediction_sha256": sha256_file(args.out),
            "gsc01_source_sha256": {p.name: sha256_file(p) for p in sorted((HERE / "gsc01").glob("*.py"))},
            "fda04a_source_sha256": {p.name: sha256_file(p) for p in sorted((HERE / "fda04a").glob("*.py"))},
            "network_audit_hook_installed": True,
            "network_attempts": len(_NETWORK_ATTEMPTS) + len(env.meta.get("network_attempts") or ()),
            "teacher_answers_read": args.arm == "C",
            "lexical_scope": env.meta.get("lexical_scope"),
            "lexical_index_sha256": env.meta.get("lexical_index_sha256"),
            "pos_model_sha256": env.meta.get("pos_model_sha256"),
            "valency_sha256": env.meta.get("valency_sha256"),
        }
        receipt_path = args.out.with_suffix(".receipt.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "system": args.system, "arm": args.arm, "cases": n_cases,
            "decisions": dict(counts), "elapsed_s": receipt["elapsed_seconds"],
            "prediction_sha256": receipt["prediction_sha256"],
        }, ensure_ascii=False))


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--system", choices=["gsc", "l0", "l5"], required=True)
    cli.add_argument("--arm", choices=["A", "B", "C"], required=True)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pos-reference", type=Path, help="ONLY for diagnostic arm C")
    cli.add_argument("--build", type=Path)
    cli.add_argument("--lex-index", type=Path)
    cli.add_argument("--pos-model", type=Path)
    cli.add_argument("--valency", type=Path)
    cli.add_argument("--seg-weights", type=Path)
    cli.add_argument("--portable", action="store_true")
    cli.add_argument("--observe", action="store_true")
    cli.add_argument("--no-compat", action="store_true")
    cli.add_argument("--budget", type=int, default=2048)
    cli.add_argument("--width", type=int, default=8)
    cli.add_argument("--top-k", type=int, default=5)
    cli.add_argument("--disabled-rules", default="")
    cli.add_argument("--limit", type=int, default=0)
    cli.add_argument("--overwrite", action="store_true")
    args = cli.parse_args()
    run_predict(args)


if __name__ == "__main__":
    main()
