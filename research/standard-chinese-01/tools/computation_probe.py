"""Codex, 2026-12-03. Public typed read controls against the byte-pinned R2 implementation."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.computation import compute, load_backend, R2_PINS, R2_PARENT
from stcn.io import save


CASES = (
    ("precedence",("二","加","三","乘以","四","等于","多少","？"),"OK","14"),
    ("grouping",("（","二","加","三","）","乘以","四","等于","多少","？"),"OK","20"),
    ("decimal",("请","计算","1.25","加","半","。"),"OK","1.75"),
    ("unit_sum",("3","米","加","50","厘米","等于","多少","米","？"),"OK","3.5米"),
    ("unit_conversion",("三米","换算成","厘米","是","多少","？"),"OK","300厘米"),
    ("directional_conversion",("2","分钟","换算","成","多少","秒","？"),"OK","120秒"),
    ("zero_division",("4","除以","零","等于","多少","？"),"UNKNOWN",None),
    ("dimension_mismatch",("三米","换算成","千克","是","多少","？"),"UNKNOWN",None),
    ("reported_context",("他","说","三","加","五","等于","多少","？"),None,None),
    ("wrong_coordinate_boundary",("三","加","上","五"),None,None),
    ("normal_coordinate_boundary",("三","加上","五"),"OK","8"),
    ("bare_number",("三",),None,None),
)


def exercise(backend):
    results, calls, counts = {}, Counter(), Counter()
    for name, words, reference_status, reference_value in CASES:
        output = compute(words,backend=backend)
        actual = output and output["status"]
        value = output and output["result"]
        if actual != reference_status or value != reference_value:
            raise AssertionError("Public computation case deviated: "+name)
        counts["reference_matches"] += 1
        if output:
            seen = set()
            for event in output["trace"]:
                assert event["event_id"] not in seen and set(event["parents"]) <= seen
                seen.add(event["event_id"])
            counts["actual_Defined_calls"] += 1
            counts["successful_Defined_calls"] += actual == "OK"
            calls[output["call"]["function_id"]] += 1
        results[name] = output
    restore = compute(CASES[10][1],backend=backend)
    assert restore==results["normal_coordinate_boundary"]
    assert "".join(CASES[9][1])=="".join(CASES[10][1])
    return {"status":"PASS_WITH_SCOPE","candidate_revision":R2_PARENT,"source_pins":R2_PINS,
            "counts":counts,"calls":calls,"actual_results":results,
            "same_input_boundary_contrast_reversible":True,
            "scope":"authored literal-only read probes; no complete E3 semantics or independent QA claim"}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    report=exercise(load_backend(a.build))
    save(a.out,report)
    print(json.dumps(report["counts"],ensure_ascii=False))
