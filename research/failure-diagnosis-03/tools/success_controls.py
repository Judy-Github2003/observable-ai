"""Codex, 2026-12-02. Label-free public prompts and separate natural support controls."""
from argparse import ArgumentParser
from gzip import open as gz
from pathlib import Path
import json


BASE = ("地图在盒子里。", "盒子在教室。", "地图在哪里？")
PROMPTS = {
    "base": BASE,
    "subject-replacement": tuple(turn.replace("地图", "钥匙") for turn in BASE),
    "wrong-direction": ("盒子在地图里。", "盒子在教室。", BASE[-1]),
    "irrelevant-description": (*BASE[:2], "这支钢笔是红色的。", BASE[-1]),
    "state-correction": (*BASE[:2], "更正，盒子在办公室。", BASE[-1]),
    "unconfirmed": ("尚未证实地图在盒子里。", BASE[1], BASE[-1]),
}
WANTED = {"base": "教室", "subject-replacement": "教室", "wrong-direction": None,
          "irrelevant-description": "教室", "state-correction": "办公室", "unconfirmed": None}


def grade(path, out):
    result = {}
    with gz(path, "rt", encoding="utf8") as source:
        for row in map(json.loads, source):
            key = row["id"]
            last = row["turns"][-1]
            actual = last["answer"]
            want = WANTED[key]
            candidate_branches = (last.get("support") or {}).get("question", {}).get("hypotheses", ())
            verified = (last.get("state") or {}).get("verified_world_write") or (last.get("state") or {}).get("external_action")
            result[key] = {"expected_location": want, "actual_answer": actual, "passed": (
                actual is None if want is None else isinstance(actual, str) and want in actual),
                "support_observed": any(item.get("support") for item in candidate_branches),
                "verified_world_write_or_action": bool(verified)}
    if result.keys() != PROMPTS.keys():
        raise ValueError("public natural prompt membership differs")
    out.write_text(json.dumps({"scope": "natural input perturbations; metamorphic checks, not same-input causal arms",
                               "results": result}, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--predictions", type=Path)
    a = p.parse_args()
    if a.predictions:
        grade(a.predictions, a.out)
    else:
        with a.out.open("x", encoding="utf8") as file:
            for key, turns in PROMPTS.items():
                print(json.dumps({"id": key, "turns": turns}, ensure_ascii=False), file=file)
