"""CLI runner for FDA-04A: D/D2 injection, paired interventions, and trace parity.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: execute all required FDA-04A real runtime experiments on the development
set and newly reviewed D/D2 reference suite, archiving complete JSON/JSONL.gz
receipts without modifying any frozen SSE-02 asset.
"""
from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from fda04a.injection import run_d_d2_suite  # noqa: E402
from fda04a.interventions import _sse02_matches_ref, run_paired_interventions, run_trace_parity  # noqa: E402
from gsc01.adapter import open_gsc_environment  # noqa: E402
from sse02.runtime import predict as sse02_predict  # noqa: E402


def load_jsonl_list(path):
    out = []
    with Path(path).open("r", encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--dev-input", type=Path, required=True)
    cli.add_argument("--dev-reference", type=Path, required=True)
    cli.add_argument("--d-specs", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--build", type=Path, required=True)
    cli.add_argument("--lex-index", type=Path, required=True)
    cli.add_argument("--pos-model", type=Path, required=True)
    cli.add_argument("--valency", type=Path, required=True)
    cli.add_argument("--n-failure", type=int, default=24)
    cli.add_argument("--n-success", type=int, default=12)
    cli.add_argument("--n-negative", type=int, default=12)
    cli.add_argument("--parity-cases", type=int, default=45)
    args = cli.parse_args()

    started = perf_counter()
    args.out.mkdir(parents=True, exist_ok=True)
    dev_inputs = load_jsonl_list(args.dev_input)
    dev_refs = {r["id"]: r for r in load_jsonl_list(args.dev_reference)}
    d_specs = load_jsonl_list(args.d_specs)

    with open_gsc_environment(
        args.build, lex_index=args.lex_index, pos_model=args.pos_model, valency=args.valency
    ) as env:
        # Partition dev items dynamically by ACTUAL frozen SSE-02 L5 performance:
        #   - failure: positive items where frozen SSE-02 L5 failed (unlicensed verb, dropped scope, etc.)
        #   - success: positive items where frozen SSE-02 L5 succeeded
        #   - negative: negative control items
        failures, successes, negatives = [], [], []
        for row in dev_inputs:
            ref = dev_refs[row["id"]]
            if ref["category"] == "negative":
                negatives.append(row)
            elif ref["category"] == "positive":
                l5 = sse02_predict(row, env.sse, arm="A", profile="L5", observe=False)
                if _sse02_matches_ref(l5, ref):
                    successes.append(row)
                else:
                    failures.append(row)

        cohorts = {
            "failure": failures[:args.n_failure],
            "success": successes[:args.n_success],
            "negative": negatives[:args.n_negative],
        }
        if len(cohorts["failure"]) < 20 or len(cohorts["success"]) < 10 or len(cohorts["negative"]) < 10:
            raise RuntimeError(
                f"insufficient cohort sizes (need >=20/10/10): "
                f"fail={len(cohorts['failure'])}, succ={len(cohorts['success'])}, neg={len(cohorts['negative'])}"
            )

        d_report = run_d_d2_suite(d_specs, env)
        inter_report = run_paired_interventions(cohorts, dev_refs, env)
        parity_rows = cohorts["failure"][:20] + cohorts["success"][:12] + cohorts["negative"][:13]
        parity_report = run_trace_parity(parity_rows, env, max_cases=args.parity_cases)

        # Save detailed per-trial records to gzipped JSONL and summary JSON.
        trials_path = args.out / "FDA04A_TRIALS.jsonl.gz"
        with gzip.open(trials_path, "wt", encoding="utf-8", compresslevel=4) as fp:
            for rec in d_report["records"]:
                fp.write(json.dumps({"kind": "d_d2"} | rec, ensure_ascii=False, separators=(",", ":")) + "\n")
            for rec in inter_report["records"]:
                fp.write(json.dumps({"kind": "intervention"} | rec, ensure_ascii=False, separators=(",", ":")) + "\n")
            for rec in parity_report["records"]:
                fp.write(json.dumps({"kind": "parity"} | rec, ensure_ascii=False, separators=(",", ":")) + "\n")

        summary = {
            "fda04a_version": "fda04a.v1",
            "elapsed_seconds": round(perf_counter() - started, 4),
            "available_pool": {"failure": len(failures), "success": len(successes), "negative": len(negatives)},
            "d_d2": {k: v for k, v in d_report.items() if k != "records"},
            "interventions": {
                "cohort_sizes": inter_report["cohort_sizes"],
                "summary": inter_report["summary"],
                "ablation_count": len(inter_report["ablation_trials"]),
                "valency_isolation_count": len(inter_report["valency_isolation_trials"]),
                "corrupt_pos_count": len(inter_report["corrupt_pos_trials"]),
            },
            "trace_parity": {k: v for k, v in parity_report.items() if k != "records"},
            "network_attempts": len(env.meta.get("network_attempts") or ()),
        }
        (args.out / "FDA04A_SUMMARY.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (args.out / "FDA04A_FULL_RECEIPTS.json").write_text(
            json.dumps({
                "summary": summary,
                "d_d2_records": d_report["records"],
                "ablation_trials": inter_report["ablation_trials"],
                "valency_isolation_trials": inter_report["valency_isolation_trials"],
                "corrupt_pos_trials": inter_report["corrupt_pos_trials"],
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
