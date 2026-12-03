"""Codex, 2026-12-03. Compose independent freeze-scored SSE02 acceptance."""
from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace
import json

from independent_recount import run


ARMS=("L0A","L5A","L5B")


def read(path):
    return json.loads(path.read_bytes())


def pct(value):
    return "未测" if value is None else f"{100*value:.2f}%"


def num(d):
    return f"{d['passed']}/{d['total']}（{pct(d['rate'])}）"


def grade(base,a,b):
    pairs=[
        ("合规正例接受率",lambda g:num(g["accept_positive"]),"A ≥95%"),
        ("明确负例拒绝率",lambda g:num(g["reject_negative"]),"A ≥98%"),
        ("全局结构和主干正确率",lambda g:num(g["structure_core_exact"]),"A ≥90%"),
        ("完整联合正确率",lambda g:num(g["joint"]),"描述"),
        ("修饰绑定 F1",lambda g:pct(g["modifier"]["f1"]),"A ≥90%"),
        ("独立词法候选召回率",lambda g:num(g["independent_pos"]["recall"]),"A ≥97%"),
        ("独立上下文 POS top1",lambda g:num(g["independent_pos"]["context"]),"A ≥90%"),
        ("最终 POS",lambda g:num(g["independent_pos"]["final"]),"描述"),
        ("非正例错误接受率",lambda g:num(g["false_accept"]),"相对 A 基线不升"),
        ("可判定覆盖",lambda g:num(g["coverage"]),"描述"),
        ("已审概念归约准确／覆盖",lambda g:num(g["abstraction_accuracy"])+" ／ "+num(g["abstraction_coverage"]),"回归观察"),
        ("词界 F1",lambda g:pct(g["boundary"]["f1"]),"B ≥90%"),
        ("整句词界完全一致",lambda g:num(g["boundary_exact"]),"描述"),
        ("关键作用域错误",lambda g:str(g["critical_scope_errors"]),"0"),
    ]
    lines=["| 指标 | SSE01 L0-A | SSE02 L5-A | SSE02 L5-B | 门槛 |",
           "|---|---:|---:|---:|---|"]
    for name,get,gate in pairs:
        lines.append("| "+" | ".join([name,get(base),get(a),get(b),gate])+" |")
    return "\n".join(lines)


def delta(after,before,key):
    return 100*(after[key]["rate"]-before[key]["rate"])


def acceptance(base,a,b):
    values=[
        a["accept_positive"]["rate"]>=.95,a["reject_negative"]["rate"]>=.98,
        a["structure_core_exact"]["rate"]>=.90,a["modifier"]["f1"]>=.90,
        a["independent_pos"]["recall"]["rate"]>=.97,a["independent_pos"]["context"]["rate"]>=.90,
        b["boundary"]["f1"]>=.90,
        a["critical_scope_errors"]==b["critical_scope_errors"]==0,
        not a["verified_fact_writes"] and not b["verified_fact_writes"],
    ]
    old=a["groups"].get("old_predicate_unregistered",{})
    stage=dict(core_gain_pp=delta(a,base,"structure_core_exact"),
               admission_gain_pp=delta(a,base,"accept_positive"),
               negative_gain_pp=delta(a,base,"reject_negative"),
               false_accept_delta_pp=delta(a,base,"false_accept"),
               new_word_correct=old.get("structure_core_exact"))
    status="PASS" if all(values) else "PARTIAL"
    return status,stage


def verify_correspondence(official,recount):
    fields={"accept_positive":"positive_accept","reject_negative":"negative_reject","false_accept":"false_accept",
            "coverage":"coverage","boundary_exact":"boundary_exact"}
    diffs=[]
    for x,y in fields.items():
        old=official[x]
        new=recount["metrics"][y]
        if (old["passed"],old["total"])!=(new["n"],new["d"]):
            diffs.append({"field":x,"official":[old["passed"],old["total"]],"independent":[new["n"],new["d"]]})
    if official["cases"]!=recount["counts"]["cases"]:
        diffs.append({"field":"cases","official":official["cases"],"independent":recount["counts"]["cases"]})
    return diffs


def main(args):
    scores={}
    audit={}
    discrepancies={}
    args.evidence.mkdir(parents=True,exist_ok=True)
    for arm in ARMS:
        report=args.evidence/f"INDEPENDENT_{arm}_RECOUNT.json"
        run(SimpleNamespace(inputs=args.panel/"sealed.inputs.jsonl",references=args.panel/"sealed.reference.jsonl",
                            prediction=args.official/f"{arm}.jsonl.gz",out=report,arm=arm))
        audit[arm]=read(report)
        scores[arm]=read(args.official/f"{arm}.grade.json")
        discrepancies[arm]=verify_correspondence(scores[arm],audit[arm])
    base,a,b=(scores[arm] for arm in ARMS)
    status,stage=acceptance(base,a,b)
    target=stage["new_word_correct"]
    parts=[
        "## 冻结答卷",
        "",
        f"总体实测 **{status}**。当前脚本按固定指标比较基线和新候选，资产、历史和发布证据在研究总报告单列。",
        "",
        grade(base,a,b),
        "",
        f"同一封存卷下，A 正例接受变化 {stage['admission_gain_pp']:+.2f} 个百分点，结构与主干变化 {stage['core_gain_pp']:+.2f} 个百分点，明确拒绝变化 {stage['negative_gain_pp']:+.2f} 个百分点，错误接受变化 {stage['false_accept_delta_pp']:+.2f} 个百分点。预定阶段目标分别要求正例接受至少 +30 个百分点、结构主干至少 +25 个百分点，并保持错收率。",
    ]
    if target:
        parts.extend(["",f"旧配价表未登记谓词组有 {target['total']} 条正例，完整结构主干正确 {num(target)}。目标为 60%。"])
    for arm in ARMS:
        p=audit[arm]
        ci=p["scenario_cluster_bootstrap95"]["positive_accept"]
        scope=p["counts"]
        parts.extend(["", f"{arm} 共 {scope['scope_gold']} 条明确作用域标签，其中 {scope['scope_accepted']} 条被接受；独立复计发现 {scope['scope_failed_case']} 条关键错误。显式未知组见 {scope['unknown_label']} 条，其中 {scope['unknown_accepted']} 条被接受，{scope['unknown_slot_lost']} 条在输出丢失对应未知槽。"])
        if ci:
            parts.extend([f"按 {p['groups']} 个标注簇重抽样，正例接受率的 95% 区间为 {pct(ci[0])} 至 {pct(ci[1])}。"])
    errors=sum(map(len,discrepancies.values()))
    parts.extend(["",f"独立逐行复计与正式评分在准入、明确拒绝、错收、判定覆盖、整句词界及案例数上的不一致项为 {errors}。POS 的可用性和未经上下文修正的默认分数在复计中分别统计。"])
    accept=args.evidence/"INDEPENDENT_ACCEPTANCE.md"
    text=accept.read_text(encoding="utf-8-sig")
    accept.write_text(text.split("## 冻结答卷")[0]+"\n".join(parts)+"\n",encoding="utf8",newline="\n")
    (args.evidence/"INDEPENDENT_ACCEPTANCE_CHECKS.json").write_text(json.dumps(
        {"status":status,"phase_progress":stage,"discrepancies":discrepancies,
         "arm_coverage":{k:v["counts"]["cases"] for k,v in audit.items()},
         "manifest_scope":"Automated score cross-check, authored cohort shortfall and external human review are separate."},
        ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for flag in ("panel","official","evidence"):
        p.add_argument("--"+flag,type=Path,required=True)
    main(p.parse_args())
