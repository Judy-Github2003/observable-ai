"""Codex, 2026-12-02. Create privacy-safe receipts and portable final patch differences."""
from argparse import ArgumentParser
from collections import Counter
from csv import DictWriter
from difflib import unified_diff
from pathlib import Path
import subprocess

from common import FDA03, TASK, assets, checksum, read, save, verify, write_line


def record_custody(build, root, evidence):
    fda = build / "failure-diagnosis-03"
    parent_index = fda / "operations/PRIVATE_EVIDENCE_INDEX.json"
    parent = read(parent_index)
    verified_count = 0
    for row in parent["files"]:
        target = fda / "private" / row["path"]
        if not target.is_file() or target.stat().st_size != row["bytes"] or checksum(target) != row["sha256"]:
            raise ValueError("A frozen FDA-03 file changed")
        verified_count += 1
    previous_head = subprocess.check_output(["git","-C",str(fda/"worktree"),"rev-parse","HEAD"], timeout=30).decode().strip()
    if verified_count != 317 or previous_head != FDA03:
        raise ValueError("Expected frozen FDA-03 baseline")
    baseline = verify(build)
    before = read(root / "private/panels/BASELINE_RECEIPT.json")
    if any(baseline[name] != value for name,value in before.items() if name in baseline):
        raise ValueError("A frozen E3 asset changed")
    save(TASK / "BASELINE_RECEIPT.json", before | {
        "postrun_exact_match": True, "fda03_frozen_private_files_verified": verified_count,
        "fda03_frozen_private_index_sha256": checksum(parent_index),
    })
    results = []
    private = root / "private"
    for path in sorted(private.rglob("*")):
        if not path.is_file() or "app" in path.relative_to(private).parts or path.name.endswith(".pending"):
            continue
        key = path.relative_to(private).as_posix()
        a = path.stat()
        h = checksum(path)
        z = path.stat()
        if (a.st_size,a.st_mtime_ns) != (z.st_size,z.st_mtime_ns):
            raise ValueError("Current FR01 evidence is being written")
        results.append({"relative":key,"sha256":h,"bytes":a.st_size})
    index = root / "operations/FR01_PRIVATE_INDEX.json"
    save(index, {"status":"VERIFIED","files":results,"scope":"private evidence; excludes reinstantiated staged apps"})
    save(evidence / "PRIVATE_INDEX_RECEIPT.json", {"status":"PASS","files":len(results),
          "index_sha256":checksum(index),"bytes":sum(row["bytes"] for row in results),
          "categories":dict(Counter(row["relative"].split("/")[0].split("-")[0] for row in results)),
          "historical_frozen_files_verified":verified_count})


def version_receipts(build, root, evidence):
    base, _ = assets(build)
    pins = read(evidence / "PATCH_FREEZE.json")["code_sha256"]
    changes, diff_digests = {}, {}
    for name, pin in sorted(pins.items()):
        new = TASK / name
        if checksum(new) != pin:
            raise ValueError("Frozen candidate changed during evidence preparation")
        task = new.parent.parent.name.upper()
        source = base / "app" / "sl02" / new.name
        before = source.read_text(encoding="utf8").splitlines(keepends=True) if source.is_file() else []
        after = new.read_text(encoding="utf8").splitlines(keepends=True)
        change = tuple(unified_diff(before, after, fromfile="a/sl02/" + new.name if before else "/dev/null",
                                    tofile="b/sl02/" + new.name))
        file = new.parent.parent / (new.stem + ".diff")
        file.write_bytes("".join(change).encode("utf8"))
        diff_digests[name] = checksum(file)
        changes[task] = changes.get(task, 0) + sum(x.startswith(("+","-")) and not x.startswith(("+++","---")) for x in change)
    data = (
        {"task":"T1","attempt":1,"status":"FROZEN","mechanism":"typed full Theme and overt source",
         "trigger":"original tokens and independent exact typed Theme witness",
         "development_evidence":"evidence/T1_DEVELOPMENT.json","rollback":"replay --arm B-off"},
        {"task":"T2","attempt":1,"status":"SUPERSEDED","mechanism":"scalar matcher plus noun contracts",
         "failure":"short hundreds and hierarchical mixed scales were not constructed",
         "development_evidence":"evidence/NATIVE_V1_METRICS.json","rollback":"private prior candidate retained"},
        {"task":"T2","attempt":2,"status":"FROZEN","mechanism":"explicit cardinal and scale contract",
         "failure":"count scalar still reaches unrestricted agent as PARTIAL on one development negative",
         "development_evidence":"evidence/T2_DEVELOPMENT.json","rollback":"replay --arm B-off"},
    )
    with (TASK / "PATCH_LEDGER.jsonl").open("w", encoding="utf8", newline="\n") as target:
        for row in data:
            family = row["task"].lower()
            write_line(target, row | {
                "research_code_sha256": {key: value for key,value in pins.items() if f"/{family}/" in key}
                                         if row["status"]=="FROZEN" else {},
                "diff_sha256": {key: value for key,value in diff_digests.items() if f"/{family}/" in key}
                               if row["status"]=="FROZEN" else {},
            })
    save(evidence / "PATCH_DIFF_COUNTS.json",changes)
    return changes


def table(path, fields, rows):
    with path.open("w", encoding="utf8", newline="") as output:
        writer = DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def score_tables(root, evidence, changes):
    native = read(evidence / "NATIVE_METRICS.json")
    independent = read(evidence / "INDEPENDENT_METRICS.json")
    official = read(evidence / "OFFICIAL_TEST_METRICS.json")
    profiles = [(native,"native"),(official,"official_test"),(independent,"sealed")]
    outputs = []
    for source, profile in profiles:
        for arm, report in source["arms"].items():
            for panel, counts in sorted(report["scopes"].items()):
                outputs.append({"task":panel.split("/")[0] if profile=="sealed" else "T1+T2",
                    "panel":profile+"/"+panel, "arm":arm, "input_n":counts.get("cases",counts.get("inputs")),
                    "reference_comparable_n":counts.get("comparable",0), "trace_incomplete_n":counts.get("trace_incomplete",0),
                    "layout_matched_n":counts.get("layout_matched",0), "empty_type_guard_n":counts.get("empty_type_guard",0),
                    "exact_role_domain_n":counts.get("exact_role_domain",0),
                    "correct_joint_domain_n":counts.get("correct_joint_domain",0),
                    "loss_computed_n":counts.get("loss_computed","not_applicable"),
                    "nonzero_gradient_n":counts.get("nonzero_gradient","not_applicable"),
                    "correct_root_n":counts.get("root_generated","not_applicable"),
                    "correct_retained_n":counts.get("root_retained","not_applicable"),
                    "correct_top1_n":counts.get("root_top1","not_applicable"),
                    "correct_accepted_n":counts.get("root_accepted","not_applicable"),
                    "wrong_accepted_n":counts.get("wrong_accept",counts.get("negative_false_accept","not_applicable")),
                    "correct_qa_n":"not_applicable","correct_reject_n":counts.get("correct_control","not_applicable"),
                    "evidence_ref":"evidence/" + {"native":"NATIVE_METRICS","official_test":"OFFICIAL_TEST_METRICS",
                                                  "sealed":"INDEPENDENT_METRICS"}[profile] + ".json",
                })
    table(TASK / "PAIRED_METRICS.csv", list(outputs[0]), outputs)
    cost = []
    for task, arm, attempts, calls, objects, limitation in (
        ("T1","A",0,0,0,"not run; no independently isolated and same-budget teacher execution"),
        ("T2","A",0,0,0,"not run; no independently isolated and same-budget teacher execution"),
        ("T1","guided",1,1,2,"development elapsed in T1 report; model tokens and pricing have no service receipt"),
        ("T2","guided",2,1,2,"developer wall time encompasses work and wait; active model tokens not metered"),
        ("both","verification",0,0,0,"sum of verified batch wall times is neither CPU nor total elapsed"),
        ("both","prior_FDA03_sunk",0,0,0,"prior infrastructure cost not measured in this study"),
    ):
        cost.append({"task":task,"arm":arm,"teacher_model":"Codex" if arm=="guided" else "not_applicable",
             "model_version":"UNKNOWN" if arm=="guided" else "not_applicable","session_id":"desktop independent task unit" if arm=="guided" else "not_applicable",
             "independence_status":"UNPAIRED_GUIDED_REPAIR","input_tokens":"UNKNOWN","output_tokens":"UNKNOWN",
             "token_measurement_source":"no billable token receipt", "elapsed_seconds":
             read(evidence/"RUN_COUNTS.json")["wall_seconds_summed"] if arm=="verification" else "UNKNOWN",
             "teacher_calls":calls,"tool_calls":"UNKNOWN",
             "replays":read(evidence/"RUN_COUNTS.json")["runs"] if arm=="verification" else "see_development_receipt" if arm=="guided" else 0,
             "patch_attempts":attempts,"changed_lines":changes.get(task,0) if arm=="guided" else 0,
             "changed_objects":objects,"diagnostic_cpu_seconds":"UNKNOWN","verification_cpu_seconds":"UNKNOWN",
             "cost_currency":"UNKNOWN","cost_actual":"UNKNOWN","evidence_ref":
             "evidence/"+task+"_DEVELOPMENT.json" if arm=="guided" else "evidence/RUN_COUNTS.json",
             "limitations":limitation})
    table(TASK/"TEACHER_COST.csv",list(cost[0]),cost)


def prepare(build, root):
    evidence = TASK/"evidence"
    prereg = read(root/"operations/PRE_REGISTRATION_INITIAL.json")
    save(TASK/"PRE_REGISTRATION.json", prereg | {
        "initial_sha256":checksum(root/"operations/PRE_REGISTRATION_INITIAL.json"),
        "final_input_pins_ref":"evidence/PANEL_CUSTODY.json and REFERENCE_CUSTODY.json",
    })
    save(TASK/"ARM_INDEPENDENCE.json", {
        "status":"UNPAIRED_GUIDED_REPAIR", "conventional_teacher":"NOT_RUN", "guided_teacher":"EXECUTED_T1_AND_T2",
        "scope":"shared desktop filesystem; no isolated common-budget A/B claim",
        "tested_student_arms":["E3","T1","T2","B","B-off"],
        "independent_exam_author":"separate no-fork author received only task domains and frozen frame definitions",
        "blind_scoring":"deterministic frozen scorer, opaque arm handles; retagged after first complete scoring",
        "same_budget_A_B_causal_estimand":None,
    })
    private = root/"private"
    a = read(private/"sealed-confirmed/SANITIZED_REFERENCE_CUSTODY.json")
    contract = private/"sealed-author/reference-contract-audit.json"
    policy = read(contract)
    a.update(contract_review={"panels":{task:data["counts"] for task,data in policy["panels"].items()},
                              "sha256":checksum(contract),
                              "notes":"3 T1 positive explicit-source slots absent in current acquire contract. 41 strictly achievable reference rows, all missed. All 70 T2 positive rows compatible. 20/24 T1 and 23/36 T2 negatives have some structurally compatible prohibited pattern. Frozen reference and grading were not changed."})
    save(TASK/"REFERENCE_CUSTODY.json",a)
    changes = version_receipts(build,root,evidence)
    score_tables(root,evidence,changes)
    record_custody(build,root,evidence)
    print("Receipts, diff and frozen post-run custody verified")


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    for opt in ("build","root"):
        p.add_argument("--"+opt,type=Path,required=True)
    a=p.parse_args()
    prepare(a.build,a.root)
