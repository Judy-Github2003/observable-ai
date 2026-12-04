#!/usr/bin/env python3
"""Independent out-of-process evaluator for OA-FUSION-02 (A1-A8).

Zero student source imports: invokes frozen candidate CLI JAR and Spring Boot JAR
as external processes on JDK 28 EA (and JDK 27 for Spring Modulith verification),
comparing every prediction against independent Python reference oracles.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"c:\自研逻辑模型")
BASE = ROOT / "build" / "oa-fusion-02"
WORKTREE = BASE / "worktree"
EVAL_DIR = BASE / "eval"
EVIDENCE = BASE / "evidence"
ARTIFACTS = BASE / "artifacts"

JDK27_JAVA = r"C:\自研逻辑模型\build\oa-fusion-01-prestart\toolchains\jdk27\jdk-27.0.1.1\bin\java.exe"
JDK28_JAVA = r"C:\自研逻辑模型\build\oa-fusion-01-prestart\toolchains\jdk28\jdk-28\bin\java.exe"

CLI_JAR = ARTIFACTS / "oa-fusion-runtime.jar"
SPRING_JAR = ARTIFACTS / "oa-fusion-spring.jar"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_jar(java_exe: str, jar_path: Path, args: list[str], *, timeout: int = 120) -> dict:
    cmd = [java_exe, "-Dfile.encoding=UTF-8", "-jar", str(jar_path), *args]
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 2)
    return {
        "cmd": cmd,
        "exit": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_ms": elapsed_ms,
    }


def parse_run_line(stdout: str) -> tuple[str, str, str]:
    lines = [l for l in stdout.splitlines() if l.strip()]
    if not lines:
        return ("EMPTY", "", "")
    parts = lines[-1].split("\t")
    while len(parts) < 3:
        parts.append("")
    return (parts[0], parts[1], parts[2])


def parse_trace_tsv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_batch_tsv(path: Path, rows: list[tuple[str, str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write("id\tdomain\targs\n")
        for rid, dom, arg in rows:
            f.write(f"{rid}\t{dom}\t{arg}\n")


def read_batch_out(path: Path) -> dict[str, dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return {row["id"]: row for row in csv.DictReader(f, delimiter="\t")}


def evaluate_a4_modulith(out_dir: Path) -> dict:
    res = run_jar(JDK27_JAVA, SPRING_JAR, ["verify-modules"])
    (out_dir / "a4_modulith_jdk27.stdout.txt").write_text(res["stdout"], encoding="utf-8")
    (out_dir / "a4_modulith_jdk27.stderr.txt").write_text(res["stderr"], encoding="utf-8")
    modules = {}
    for line in res["stdout"].splitlines():
        if line.startswith("module\t"):
            cols = line.split("\t")
            mod_name = cols[1]
            info = dict(c.split("=", 1) for c in cols[2:] if "=" in c)
            modules[mod_name] = info
    expected = {"contract", "kernel", "language", "runtime", "observation", "providers", "spring"}
    passed = res["exit"] == 0 and expected.issubset(set(modules.keys()))
    return {
        "criterion": "A4",
        "status": "PASS" if passed else "FAIL",
        "jdk": "JDK 27 (27.0.1.1)",
        "exit": res["exit"],
        "elapsed_ms": res["elapsed_ms"],
        "module_count": len(modules),
        "modules": modules,
    }


def evaluate_a3_beans_and_parity(out_dir: Path) -> dict:
    beans = run_jar(JDK28_JAVA, SPRING_JAR, ["inspect-beans"])
    (out_dir / "a3_spring_beans.stdout.txt").write_text(beans["stdout"], encoding="utf-8")
    bean_providers = [l.split("\t") for l in beans["stdout"].splitlines() if l.startswith("bean_provider\t")]

    # Shared 18-case multi-domain + extension + negative-control parity batch
    cases = [
        ("P01", "MATH", "9007199254740993 - 2", "OK", "9007199254740991"),
        ("P02", "MATH", "123456789 * 2", "OK", "246913578"),
        ("P03", "MATH", "derive Density(block) from Mass(block)=10 kg; Volume(block)=2 m3", "OK", "5 kg/m3"),
        ("P04", "MATH", "predict 5 from 0:1,1:3,2:5,3:7", "OK", "11"),
        ("P05", "MATH", "invoke range_normalize(value=i64:75[unit=celsius],min=i64:0[unit=celsius],max=i64:100[unit=celsius]) -> Int64[unit=percent,role=normalized_ratio]", "OK", "75"),
        ("P06", "MATH", "invoke range_normalize(value=i64:150[unit=celsius],min=i64:0[unit=celsius],max=i64:100[unit=celsius]) -> Int64[unit=percent]", "OK", "100"),
        ("P07", "MATH", "invoke range_normalize(value=i64:50[unit=celsius],min=i64:0[unit=fahrenheit],max=i64:100[unit=celsius]) -> Int64[unit=percent]", "REJECTED", ""),
        ("P08", "MATH", "invoke range_normalize(value=i64:50[unit=m],min=i64:100[unit=m],max=i64:100[unit=m]) -> Int64[unit=percent]", "REJECTED", ""),
        ("P09", "LOGIC", "true AND (false OR true)", "OK", "true"),
        ("P10", "LOGIC", "NOT (true AND false)", "OK", "true"),
        ("P11", "LOGIC", "synthesize bit(7) from 0:false,1:true,2:false,3:true,4:false,5:true,6:false", "OK", "true"),
        ("P12", "LOGIC", "diagnose RETRIEVAL", "OK", "DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE:OBSERVE_STAGE"),
        ("P13", "CODE", "LET x = 5 IN x - 2", "OK", "3"),
        ("P14", "CODE", "predict 6 from 0:0,1:2,2:4,3:6", "OK", "12"),
        ("P15", "CODE", "invoke range_normalize(value=i64:20,min=i64:0,max=i64:80) -> Int64[unit=percent]", "OK", "25"),
        ("P16", "SEMANTIC", "甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？", "OK", "3"),
        ("P17", "SEMANTIC", "甲有10个苹果，给了乙3个苹果，又给了丙2个苹果。甲现在有多少个苹果？", "OK", "5"),
        ("P18", "SEMANTIC", "甲想给乙2个苹果。", "UNRESOLVED", ""),
    ]
    batch_in = out_dir / "parity_input.tsv"
    write_batch_tsv(batch_in, [(c[0], c[1], c[2]) for c in cases])

    cli_out = out_dir / "parity_cli_out.tsv"
    cli_trace = out_dir / "parity_cli_trace.tsv"
    cli_notrace_out = out_dir / "parity_cli_notrace_out.tsv"
    spr_out = out_dir / "parity_spring_out.tsv"
    spr_trace = out_dir / "parity_spring_trace.tsv"
    spr_notrace_out = out_dir / "parity_spring_notrace_out.tsv"

    r_cli = run_jar(JDK28_JAVA, CLI_JAR, ["batch", "--with-extension-provider", "--input", str(batch_in), "--output", str(cli_out), "--trace", str(cli_trace)])
    r_cli_nt = run_jar(JDK28_JAVA, CLI_JAR, ["batch", "--with-extension-provider", "--input", str(batch_in), "--output", str(cli_notrace_out)])
    r_spr = run_jar(JDK28_JAVA, SPRING_JAR, ["batch", "--input", str(batch_in), "--output", str(spr_out), "--trace", str(spr_trace)])
    r_spr_nt = run_jar(JDK28_JAVA, SPRING_JAR, ["batch", "--input", str(batch_in), "--output", str(spr_notrace_out)])

    cli_rows = read_batch_out(cli_out)
    cli_nt_rows = read_batch_out(cli_notrace_out)
    spr_rows = read_batch_out(spr_out)
    spr_nt_rows = read_batch_out(spr_notrace_out)

    oracle_pass = 0
    cli_spring_equal = 0
    cli_trace_equal = 0
    spr_trace_equal = 0
    per_item = []
    for cid, dom, arg, exp_st, exp_val in cases:
        cr = cli_rows[cid]
        sr = spr_rows[cid]
        cnt = cli_nt_rows[cid]
        snt = spr_nt_rows[cid]
        ok_oracle = (cr["status"] == exp_st and (exp_val == "" or cr["value"] == exp_val))
        ok_parity = (cr["status"], cr["value"], cr["reason"]) == (sr["status"], sr["value"], sr["reason"])
        ok_ct = (cr["status"], cr["value"], cr["reason"]) == (cnt["status"], cnt["value"], cnt["reason"])
        ok_st = (sr["status"], sr["value"], sr["reason"]) == (snt["status"], snt["value"], snt["reason"])
        if ok_oracle:
            oracle_pass += 1
        if ok_parity:
            cli_spring_equal += 1
        if ok_ct:
            cli_trace_equal += 1
        if ok_st:
            spr_trace_equal += 1
        per_item.append({
            "id": cid, "domain": dom, "expected_status": exp_st, "expected_value": exp_val,
            "cli": [cr["status"], cr["value"], cr["reason"], int(cr["elapsed_ns"])],
            "spring": [sr["status"], sr["value"], sr["reason"], int(sr["elapsed_ns"])],
            "oracle_ok": ok_oracle, "cli_spring_parity": ok_parity,
            "cli_trace_parity": ok_ct, "spring_trace_parity": ok_st,
        })

    # Audit FDA trace events (A1 + A7)
    cli_events = parse_trace_tsv(cli_trace)
    spr_events = parse_trace_tsv(spr_trace)
    mechanisms_seen = sorted({e["mechanism"] for e in spr_events})
    l2g_to_formal = [e for e in spr_events if e["run_id"] in ("P16", "P17") and e["mechanism"] in ("L2G-BRIDGE", "ES-FORMAL", "SL2-STATE", "NETWORK-DISCOVER", "NETWORK-BIND")]
    ext_events = [e for e in spr_events if e["run_id"] == "P05" and e["mechanism"] == "EXT-RANGE-NORM"]

    # A2 negative controls: CLI without --with-extension-provider & Spring with --oa.providers.extension.enabled=false
    cli_no_ext = run_jar(JDK28_JAVA, CLI_JAR, ["run", "MATH", cases[4][2]])
    spr_no_ext = run_jar(JDK28_JAVA, SPRING_JAR, ["--oa.providers.extension.enabled=false", "run", "MATH", cases[4][2]])
    # Static source check: central dispatcher/runtime must NOT mention range_normalize or GenericRangeNormalizationProvider
    net_src = (WORKTREE / "oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedCapabilityNetwork.kt").read_text(encoding="utf-8")
    rt_src = (WORKTREE / "oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedRuntime.kt").read_text(encoding="utf-8")
    zero_central_hardcoding = (
        "range_normalize" not in net_src and "GenericRangeNormalizationProvider" not in net_src
        and "range_normalize" not in rt_src and "GenericRangeNormalizationProvider" not in rt_src
    )

    return {
        "a1_network": {
            "status": "PASS" if (oracle_pass == len(cases) and len(l2g_to_formal) >= 4) else "FAIL",
            "oracle_pass": f"{oracle_pass}/{len(cases)}",
            "distinct_mechanisms_observed": mechanisms_seen,
            "cross_mechanism_l2g_formal_events": len(l2g_to_formal),
        },
        "a2_extensibility": {
            "status": "PASS" if (
                zero_central_hardcoding
                and parse_run_line(cli_no_ext["stdout"])[0] == "UNRESOLVED"
                and parse_run_line(spr_no_ext["stdout"])[0] == "UNRESOLVED"
                and len(ext_events) >= 2
                and all(x["oracle_ok"] for x in per_item if x["id"] in ("P05", "P06", "P07", "P08", "P15"))
            ) else "FAIL",
            "zero_central_hardcoding": zero_central_hardcoding,
            "cli_without_ext_flag": parse_run_line(cli_no_ext["stdout"]),
            "spring_with_ext_disabled": parse_run_line(spr_no_ext["stdout"]),
            "ext_fda_events_on_P05": len(ext_events),
        },
        "a3_spring_di": {
            "status": "PASS" if (beans["exit"] == 0 and len(bean_providers) == 9 and cli_spring_equal == len(cases)) else "FAIL",
            "spring_provider_beans": len(bean_providers),
            "bean_names": [b[1] for b in bean_providers],
            "cli_vs_spring_parity": f"{cli_spring_equal}/{len(cases)}",
            "cli_wall_ms": r_cli["elapsed_ms"],
            "spring_wall_ms": r_spr["elapsed_ms"],
            "cli_compute_ms_sum": round(sum(int(r["elapsed_ns"]) for r in cli_rows.values()) / 1e6, 3),
            "spring_compute_ms_sum": round(sum(int(r["elapsed_ns"]) for r in spr_rows.values()) / 1e6, 3),
        },
        "a7_fda_trace_parity": {
            "status": "PASS" if (cli_trace_equal == len(cases) and spr_trace_equal == len(cases) and len(cli_events) > 0 and len(spr_events) > 0) else "FAIL",
            "cli_trace_on_vs_off": f"{cli_trace_equal}/{len(cases)}",
            "spring_trace_on_vs_off": f"{spr_trace_equal}/{len(cases)}",
            "cli_trace_event_count": len(cli_events),
            "spring_trace_event_count": len(spr_events),
        },
        "per_item": per_item,
    }


def evaluate_a5_lifecycle(out_dir: Path) -> dict:
    cli_db = out_dir / "a5_cli_lifecycle.sqlite"
    spr_db = out_dir / "a5_spring_lifecycle.sqlite"
    for p in (cli_db, spr_db):
        if p.exists():
            p.unlink()
    r_cli = run_jar(JDK28_JAVA, CLI_JAR, ["lifecycle-check", str(cli_db)])
    r_spr = run_jar(JDK28_JAVA, SPRING_JAR, ["lifecycle-check", str(spr_db)])
    (out_dir / "a5_cli.stdout.txt").write_text(r_cli["stdout"], encoding="utf-8")
    (out_dir / "a5_spring.stdout.txt").write_text(r_spr["stdout"], encoding="utf-8")

    def parse_kv(text: str) -> dict[str, str]:
        out = {}
        for line in text.splitlines():
            for tok in line.split("\t"):
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    out[k] = v
        return out

    ckv = parse_kv(r_cli["stdout"])
    skv = parse_kv(r_spr["stdout"])

    # Reopen check on Spring-written SQLite from a fresh process: v1 stays revoked, v2 executes!
    reopen_q = run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(spr_db), "LOGIC", "query lc-rule(generation=holdout,source=hot,state=valid)"])
    reopen_res = parse_run_line(reopen_q["stdout"])

    ok = (
        r_cli["exit"] == 0 and r_spr["exit"] == 0
        and ckv.get("bad_revoke_false_events") == "0"
        and skv.get("bad_revoke_false_events") == "0"
        and skv.get("cache_invalidations") == "3"
        and skv.get("audit_processed") == "3"
        and skv.get("cache_dup_ignored") == "1"
        and skv.get("audit_dup_ignored") == "1"
        and skv.get("spring_deliveries") == "4"
        and reopen_res[0] == "OK" and reopen_res[1] == "true"
    )
    return {
        "criterion": "A5",
        "status": "PASS" if ok else "FAIL",
        "cli": ckv,
        "spring": skv,
        "reopen_query": list(reopen_res),
    }


def evaluate_a6_frozen_regression(out_dir: Path) -> dict:
    # D/D2 zero-search VALIDATE tests using ExternalReference.kt exact wire format:
    # text|StructureKind|Scope|clauseStart:clauseEnd|predStart:predEnd|role:s:e,...
    valid_ref = "甲有5个苹果|POSSESSION|ASSERTED|0:6|1:2|actor:0:1,quantity:2:3,unit:3:4,item:4:6"
    # D2 tampered: negation prefix "没有" conflicts with claimed ASSERTED scope -> SCOPE_CONFLICT
    tampered_ref = "甲没有5个苹果|POSSESSION|ASSERTED|0:7|2:3|actor:0:1,quantity:3:4,unit:4:5,item:5:7"
    t_valid = out_dir / "a6_d_valid_trace.tsv"
    t_tamp = out_dir / "a6_d2_tamper_trace.tsv"
    r_d = run_jar(JDK28_JAVA, CLI_JAR, ["run", "--trace", str(t_valid), "VALIDATE", valid_ref])
    r_d2 = run_jar(JDK28_JAVA, CLI_JAR, ["run", "--trace", str(t_tamp), "VALIDATE", tampered_ref])
    d_events = parse_trace_tsv(t_valid)
    d2_events = parse_trace_tsv(t_tamp)
    d_zero_search = any("search_attempts=0" in e["reason"] for e in d_events if e["mechanism"] == "GSC-VALID")
    d2_zero_search = any("search_attempts=0" in e["reason"] for e in d2_events if e["mechanism"] == "GSC-VALID")

    # Compare 4-domain default controls against PR #27 CANDIDATE_SEAL.json expected values
    controls = [
        ("MATH", "9007199254740993 - 2", ("OK", "9007199254740991")),
        ("LOGIC", "true AND (false OR true)", ("OK", "true")),
        ("CODE", "LET x = 5 IN x - 2", ("OK", "3")),
        ("SEMANTIC", "甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？", ("OK", "3")),
    ]
    ctrl_results = []
    for dom, req, exp in controls:
        rc = run_jar(JDK28_JAVA, CLI_JAR, ["run", dom, req])
        rs = run_jar(JDK28_JAVA, SPRING_JAR, ["run", dom, req])
        pc = parse_run_line(rc["stdout"])
        ps = parse_run_line(rs["stdout"])
        ctrl_results.append({
            "domain": dom, "request": req, "expected": list(exp),
            "cli": list(pc[:2]), "spring": list(ps[:2]),
            "ok": pc[:2] == exp and ps[:2] == exp,
        })

    # Verify D valid accepted AND D2 tamper rejected cleanly, BOTH with search_attempts == 0
    d_out = parse_run_line(r_d["stdout"])
    d2_out = parse_run_line(r_d2["stdout"])
    ok = (
        all(c["ok"] for c in ctrl_results)
        and d_zero_search and d2_zero_search
        and d_out[0] == "OK" and d_out[1] == "valid"
        and d2_out[0] == "REJECTED" and d2_out[2] == "SCOPE_CONFLICT"
    )
    return {
        "criterion": "A6",
        "status": "PASS" if ok else "FAIL",
        "four_domain_controls": ctrl_results,
        "d_valid_out": list(d_out),
        "d_zero_search": d_zero_search,
        "d2_tamper_out": list(d2_out),
        "d2_zero_search": d2_zero_search,
    }


def _write_ast(path: Path, expr: dict) -> Path:
    path.write_text(json.dumps(expr, ensure_ascii=False), encoding="utf-8")
    return path


def _write_cases(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write("id\targuments\texpected\n")
        for cid, a, e in rows:
            f.write(f"{cid}\t{a}\t{e}\n")
    return path


def _write_unlabeled(path: Path, rows: list[tuple[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write("id\targuments\n")
        for cid, a in rows:
            f.write(f"{cid}\t{a}\n")
    return path


def evaluate_a8_recursive_composition(out_dir: Path) -> dict:
    """Independent out-of-process study for P3 (A8): C = A + B -> E = C + D across 2 heterogeneous chains + distractors."""
    p3_dir = out_dir / "a8_recursive"
    if p3_dir.exists():
        shutil.rmtree(p3_dir)
    p3_dir.mkdir(parents=True)

    # ---------- CHAIN 1: Thermal (Int64[celsius] -> Int64[celsius] -> Str[thermal_band] -> (Str, Bool3) -> Bool3)
    # WITH type-identical pressure distractors (Int64[kpa] -> Int64[kpa] -> Str[pressure_band]) ----------
    db1 = p3_dir / "chain1.sqlite"

    # Independent Python oracle for Chain 1
    def oracle_c1_a(raw: int) -> int:
        return 85 if raw == 80 else (65 if raw == 60 else 40)

    def oracle_c1_b(cal: int) -> str:
        return "critical" if cal == 85 else ("elevated" if cal == 65 else "normal")

    def oracle_c1_d(band: str, armed: bool) -> bool:
        return (band == "critical") and armed

    # Leaf ASTs (using exact B0 CapabilityJson AST schema: condition/type/value strings)
    ast_a = _write_ast(p3_dir / "a.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "raw", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "80"}},
        "then": {"op": "const", "type": "Int64", "value": "85"},
        "else": {
            "op": "if",
            "condition": {"op": "eq", "left": {"op": "arg", "name": "raw", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "60"}},
            "then": {"op": "const", "type": "Int64", "value": "65"},
            "else": {"op": "const", "type": "Int64", "value": "40"},
        },
    })
    ast_b = _write_ast(p3_dir / "b.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "cal", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "85"}},
        "then": {"op": "const", "type": "String", "value": "critical"},
        "else": {
            "op": "if",
            "condition": {"op": "eq", "left": {"op": "arg", "name": "cal", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "65"}},
            "then": {"op": "const", "type": "String", "value": "elevated"},
            "else": {"op": "const", "type": "String", "value": "normal"},
        },
    })
    ast_d = _write_ast(p3_dir / "d.ast.json", {
        "op": "and",
        "left": {"op": "eq", "left": {"op": "arg", "name": "band", "type": "String"}, "right": {"op": "const", "type": "String", "value": "critical"}},
        "right": {"op": "arg", "name": "armed", "type": "Bool3"},
    })
    # Distractors with IDENTICAL program types (Int64->Int64, Int64->Str) but pressure/kpa semantics
    ast_da = _write_ast(p3_dir / "da.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "raw", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "80"}},
        "then": {"op": "const", "type": "Int64", "value": "999"},
        "else": {"op": "const", "type": "Int64", "value": "100"},
    })
    ast_db = _write_ast(p3_dir / "db.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "cal", "type": "Int64"}, "right": {"op": "const", "type": "Int64", "value": "999"}},
        "then": {"op": "const", "type": "String", "value": "burst"},
        "else": {"op": "const", "type": "String", "value": "safe"},
    })

    cases_a = _write_cases(p3_dir / "a.cases.tsv", [(f"a{i}", f"raw=i64:{x}", f"i64:{oracle_c1_a(x)}") for i, x in enumerate([80, 60, 20, 10], 1)])
    cases_b = _write_cases(p3_dir / "b.cases.tsv", [(f"b{i}", f"cal=i64:{x}", f"str:{oracle_c1_b(x)}") for i, x in enumerate([85, 65, 40, 0], 1)])
    cases_d = _write_cases(p3_dir / "d.cases.tsv", [
        ("d1", "band=str:critical,armed=bool:true", "bool:true"),
        ("d2", "band=str:critical,armed=bool:false", "bool:false"),
        ("d3", "band=str:elevated,armed=bool:true", "bool:false"),
        ("d4", "band=str:normal,armed=bool:false", "bool:false"),
    ])
    cases_da = _write_cases(p3_dir / "da.cases.tsv", [(f"da{i}", f"raw=i64:{x}", f"i64:{999 if x == 80 else 100}") for i, x in enumerate([80, 60, 20, 10], 1)])
    cases_db = _write_cases(p3_dir / "db.cases.tsv", [(f"db{i}", f"cal=i64:{x}", f"str:{'burst' if x == 999 else 'safe'}") for i, x in enumerate([999, 100, 50, 0], 1)])

    # Teach leaves + distractors through Spring Boot JAR!
    teach_receipts = []
    for cid, ver, purp, schema, out_t, ast_p, case_p, sem in [
        ("thermal-cal", 1, "leafA", "raw=Int64", "Int64", ast_a, cases_a, "in:raw=role:raw_temp,unit:celsius,scope:thermal;out=role:cal_temp,unit:celsius,scope:thermal"),
        ("thermal-band", 1, "leafB", "cal=Int64", "String", ast_b, cases_b, "in:cal=role:cal_temp,unit:celsius,scope:thermal;out=role:band,unit:category,scope:thermal"),
        ("thermal-dispatch", 1, "leafD", "band=String,armed=Bool3", "Bool3", ast_d, cases_d, "in:band=role:band,unit:category,scope:thermal;in:armed=role:armed,unit:flag,scope:thermal;out=role:alarm,unit:flag,scope:thermal"),
        ("pressure-cal", 1, "distA", "raw=Int64", "Int64", ast_da, cases_da, "in:raw=role:raw_pressure,unit:kpa,scope:pressure;out=role:cal_pressure,unit:kpa,scope:pressure"),
        ("pressure-band", 1, "distB", "cal=Int64", "String", ast_db, cases_db, "in:cal=role:cal_pressure,unit:kpa,scope:pressure;out=role:pband,unit:category,scope:pressure"),
    ]:
        r = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "teach", str(db1), cid, str(ver), purp, schema, out_t, str(ast_p), str(case_p), sem])
        teach_receipts.append({"id": cid, "exit": r["exit"], "line": r["stdout"].strip()})

    # Level 1: Autonomous discovery of C = A + B on 6 unseen inputs
    c_unseen = [80, 60, 45, 25, 0, 95]
    c_auto_pass = 0
    for idx, x in enumerate(c_unseen, 1):
        req = f"compose thermalBand(raw=i64:{x}[role=raw_temp,unit=celsius]) -> String[role=band,unit=category,scope=thermal]"
        r = run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", req])
        st, val, _ = parse_run_line(r["stdout"])
        if st == "OK" and val == oracle_c1_b(oracle_c1_a(x)):
            c_auto_pass += 1

    # Persist C v1 (unlabeled inputs only, zero gold labels)
    c_unlab = _write_unlabeled(p3_dir / "c.unlab.tsv", [(f"cu{i}", f"raw=i64:{x}") for i, x in enumerate([80, 60, 30, 12], 1)])
    c_persist_req = "compose thermalBand(raw=i64:80[role=raw_temp,unit=celsius]) -> String[role=band,unit=category,scope=thermal]"
    r_c_pers = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "persist", str(db1), "thermal-band-c", "1", c_persist_req, str(c_unlab)])

    # Level 2: Autonomous recursive discovery of E = C + D reusing persisted C v1 across 8 unseen heldout pairs!
    e_unseen = [(80, True), (80, False), (60, True), (60, False), (45, True), (15, False), (95, True), (0, False)]
    e_auto_pass = 0
    e_trace_depth_ok = 0
    e_first_trace_parents = []
    for idx, (x, armed) in enumerate(e_unseen, 1):
        tf = p3_dir / f"e_auto_{idx}.trace.tsv"
        req = f"compose thermalAlarm(raw=i64:{x}[role=raw_temp,unit=celsius],armed=bool:{str(armed).lower()}[role=armed,unit=flag]) -> Bool3[role=alarm,unit=flag,scope=thermal]"
        r = run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "--trace", str(tf), "LOGIC", req])
        st, val, _ = parse_run_line(r["stdout"])
        exp = str(oracle_c1_d(oracle_c1_b(oracle_c1_a(x)), armed)).lower()
        if st == "OK" and val == exp:
            e_auto_pass += 1
        events = parse_trace_tsv(tf)
        snaps = [e["reason"] for e in events if e["mechanism"] == "CAPABILITY-SNAPSHOT"]
        if idx == 1:
            e_first_trace_parents = snaps
        has_d2_a = any("id=thermal-cal|" in s and "depth=2|" in s for s in snaps)
        has_d2_b = any("id=thermal-band|" in s and "depth=2|" in s for s in snaps)
        has_d1_c = any("id=thermal-band-c|" in s and "depth=1|" in s for s in snaps)
        has_d1_d = any("id=thermal-dispatch|" in s and "depth=1|" in s for s in snaps)
        if has_d2_a and has_d2_b and has_d1_c and has_d1_d:
            e_trace_depth_ok += 1

    # Persist E v1
    e_unlab = _write_unlabeled(p3_dir / "e.unlab.tsv", [
        ("eu1", "raw=i64:80,armed=bool:true"),
        ("eu2", "raw=i64:80,armed=bool:false"),
        ("eu3", "raw=i64:60,armed=bool:true"),
        ("eu4", "raw=i64:15,armed=bool:false"),
    ])
    e_persist_req = "compose thermalAlarm(raw=i64:80[role=raw_temp,unit=celsius],armed=bool:true[role=armed,unit=flag]) -> Bool3[role=alarm,unit=flag,scope=thermal]"
    r_e_pers = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "persist", str(db1), "thermal-alarm-e", "1", e_persist_req, str(e_unlab)])

    # Verify transitive revocation of ancestor A v1 blocks BOTH C v1 and E v1!
    r_rev = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "revoke", str(db1), "thermal-cal", "1", "a" * 64])
    c_after_rev = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", c_persist_req])["stdout"])
    e_after_rev = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", e_persist_req])["stdout"])

    # Restore A v2 -> BOTH C v1 and E v1 MUST REMAIN BLOCKED!
    r_rest_a = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "restore", str(db1), "thermal-cal", "1", "2", str(cases_a)])
    c_after_a2 = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", c_persist_req])["stdout"])
    e_after_a2 = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", e_persist_req])["stdout"])

    # Rebind C v2 -> C v2 works, E v1 STILL BLOCKED!
    r_c2 = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "persist", str(db1), "thermal-band-c", "2", c_persist_req, str(c_unlab)])
    c_after_c2 = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", c_persist_req])["stdout"])
    e_after_c2 = parse_run_line(run_jar(JDK28_JAVA, SPRING_JAR, ["run", "--state", str(db1), "LOGIC", e_persist_req])["stdout"])

    # Rebind E v2 -> E v2 works across all 8 unseen cases with pinned versions (2,1,2,1)!
    r_e2 = run_jar(JDK28_JAVA, SPRING_JAR, ["meta-capability", "persist", str(db1), "thermal-alarm-e", "2", e_persist_req, str(e_unlab)])
    e2_pass = 0
    e2_trace = p3_dir / "e2_rebound.trace.tsv"
    for idx, (x, armed) in enumerate(e_unseen, 1):
        req = f"compose thermalAlarm(raw=i64:{x}[role=raw_temp,unit=celsius],armed=bool:{str(armed).lower()}[role=armed,unit=flag]) -> Bool3[role=alarm,unit=flag,scope=thermal]"
        args = ["run", "--state", str(db1), "LOGIC", req]
        if idx == 1:
            args = ["run", "--state", str(db1), "--trace", str(e2_trace), "LOGIC", req]
        st, val, _ = parse_run_line(run_jar(JDK28_JAVA, CLI_JAR, args)["stdout"])
        exp = str(oracle_c1_d(oracle_c1_b(oracle_c1_a(x)), armed)).lower()
        if st == "OK" and val == exp:
            e2_pass += 1
    e2_snaps = [e["reason"] for e in parse_trace_tsv(e2_trace) if e["mechanism"] == "CAPABILITY-SNAPSHOT"]
    e2_pins_ok = (
        any("id=thermal-cal|version=2|" in s for s in e2_snaps)
        and any("id=thermal-band|version=1|" in s for s in e2_snaps)
        and any("id=thermal-band-c|version=2|" in s for s in e2_snaps)
        and any("id=thermal-dispatch|version=1|" in s for s in e2_snaps)
    )

    # ---------- CHAIN 2: Heterogeneous Quota Signature: Str -> Int64 -> (Int64, Int64) -> Str -> Bool3 ----------
    db2 = p3_dir / "chain2.sqlite"
    ast_q_a = _write_ast(p3_dir / "qa.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "tier", "type": "String"}, "right": {"op": "const", "type": "String", "value": "gold"}},
        "then": {"op": "const", "type": "Int64", "value": "100"},
        "else": {"op": "const", "type": "Int64", "value": "20"},
    })
    ast_q_b = _write_ast(p3_dir / "qb.ast.json", {
        "op": "if",
        "condition": {"op": "eq", "left": {"op": "arg", "name": "limit", "type": "Int64"}, "right": {"op": "arg", "name": "req", "type": "Int64"}},
        "then": {"op": "const", "type": "String", "value": "exact"},
        "else": {"op": "const", "type": "String", "value": "other"},
    })
    ast_q_d = _write_ast(p3_dir / "qd.ast.json", {
        "op": "eq",
        "left": {"op": "arg", "name": "verdict", "type": "String"},
        "right": {"op": "const", "type": "String", "value": "exact"},
    })
    cases_qa = _write_cases(p3_dir / "qa.cases.tsv", [
        ("qa1", "tier=str:gold", "i64:100"), ("qa2", "tier=str:silver", "i64:20"),
        ("qa3", "tier=str:bronze", "i64:20"), ("qa4", "tier=str:free", "i64:20"),
    ])
    cases_qb = _write_cases(p3_dir / "qb.cases.tsv", [
        ("qb1", "limit=i64:100,req=i64:100", "str:exact"), ("qb2", "limit=i64:100,req=i64:50", "str:other"),
        ("qb3", "limit=i64:20,req=i64:20", "str:exact"), ("qb4", "limit=i64:20,req=i64:5", "str:other"),
    ])
    cases_qd = _write_cases(p3_dir / "qd.cases.tsv", [
        ("qd1", "verdict=str:exact", "bool:true"), ("qd2", "verdict=str:other", "bool:false"),
        ("qd3", "verdict=str:deny", "bool:false"), ("qd4", "verdict=str:none", "bool:false"),
    ])
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db2), "quota-limit", "1", "qa", "tier=String", "Int64", str(ast_q_a), str(cases_qa), "in:tier=role:tier_code,scope:quota;out=role:quota_limit,unit:units,scope:quota"])
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db2), "quota-check", "1", "qb", "limit=Int64,req=Int64", "String", str(ast_q_b), str(cases_qb), "in:limit=role:quota_limit,unit:units,scope:quota;in:req=role:requested,unit:units,scope:quota;out=role:verdict,scope:quota"])
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db2), "quota-approve", "1", "qd", "verdict=String", "Bool3", str(ast_q_d), str(cases_qd), "in:verdict=role:verdict,scope:quota;out=role:approved,scope:quota"])

    c2_unlab = _write_unlabeled(p3_dir / "c2.unlab.tsv", [
        ("u1", "tier=str:gold,req=i64:100"), ("u2", "tier=str:gold,req=i64:10"),
        ("u3", "tier=str:silver,req=i64:20"), ("u4", "tier=str:free,req=i64:9"),
    ])
    c2_req = "compose quotaVerdict(tier=str:gold[role=tier_code],req=i64:100[role=requested,unit=units]) -> String[role=verdict,scope=quota]"
    r_q_c = run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "persist", str(db2), "quota-c", "1", c2_req, str(c2_unlab)])

    q_cases = [("gold", 100, True), ("gold", 20, False), ("silver", 20, True), ("bronze", 20, True), ("free", 10, False), ("vip", 20, True)]
    q_e_pass = 0
    for tier, req_u, exp_b in q_cases:
        qreq = f"compose quotaApprove(tier=str:{tier}[role=tier_code],req=i64:{req_u}[role=requested,unit=units]) -> Bool3[role=approved,scope=quota]"
        st, val, _ = parse_run_line(run_jar(JDK28_JAVA, CLI_JAR, ["run", "--state", str(db2), "LOGIC", qreq])["stdout"])
        if st == "OK" and val == str(exp_b).lower():
            q_e_pass += 1

    # ---------- NEGATIVE CONTROL: Competing semantically-identical candidates -> conservative refusal ----------
    db3 = p3_dir / "chain3_ambig.sqlite"
    sem_a = "in:raw=role:raw_temp,unit:celsius,scope:thermal;out=role:cal_temp,unit:celsius,scope:thermal"
    sem_b = "in:cal=role:cal_temp,unit:celsius,scope:thermal;out=role:band,unit:category,scope:thermal"
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db3), "thermal-cal-a1", "1", "a1", "raw=Int64", "Int64", str(ast_a), str(cases_a), sem_a])
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db3), "thermal-cal-a2", "1", "a2", "raw=Int64", "Int64", str(ast_da), str(cases_da), sem_a])
    run_jar(JDK28_JAVA, CLI_JAR, ["meta-capability", "teach", str(db3), "thermal-band", "1", "b", "cal=Int64", "String", str(ast_b), str(cases_b), sem_b])
    ambig_res = parse_run_line(run_jar(JDK28_JAVA, CLI_JAR, ["run", "--state", str(db3), "LOGIC", c_persist_req])["stdout"])
    ambig_refused = (ambig_res[0] == "UNRESOLVED" and ambig_res[2] == "COMPETING_TYPED_COMPOSITIONS")

    all_ok = (
        c_auto_pass == len(c_unseen)
        and r_c_pers["stdout"].startswith("ACTIVE\t")
        and e_auto_pass == len(e_unseen)
        and e_trace_depth_ok == len(e_unseen)
        and r_e_pers["stdout"].startswith("ACTIVE\t")
        and c_after_rev[2] == "dependency_revoked"
        and e_after_rev[2] == "dependency_revoked"
        and c_after_a2[2] == "dependency_revoked"
        and e_after_a2[2] == "dependency_revoked"
        and c_after_c2[0] == "OK"
        and e_after_c2[2] == "dependency_revoked"
        and e2_pass == len(e_unseen)
        and e2_pins_ok
        and r_q_c["stdout"].startswith("ACTIVE\t")
        and q_e_pass == len(q_cases)
        and ambig_refused
    )
    return {
        "criterion": "A8",
        "status": "PASS" if all_ok else "FAIL",
        "chain1_thermal": {
            "leaves_and_distractors_taught": teach_receipts,
            "level1_c_autonomous_unseen": f"{c_auto_pass}/{len(c_unseen)}",
            "level1_c_persist": r_c_pers["stdout"].strip(),
            "level2_e_autonomous_unseen": f"{e_auto_pass}/{len(e_unseen)}",
            "level2_e_two_level_parent_trace_verified": f"{e_trace_depth_ok}/{len(e_unseen)}",
            "level2_e_sample_parent_snaps": e_first_trace_parents,
            "level2_e_persist": r_e_pers["stdout"].strip(),
            "after_revoke_a_v1": {"c_v1": list(c_after_rev), "e_v1": list(e_after_rev)},
            "after_restore_a_v2_before_rebind": {"c_v1": list(c_after_a2), "e_v1": list(e_after_a2)},
            "after_rebind_c_v2_before_e2": {"c_v2": list(c_after_c2), "e_v1": list(e_after_c2)},
            "after_rebind_e_v2_unseen_cli_reopen": f"{e2_pass}/{len(e_unseen)}",
            "e_v2_exact_pinned_versions_2_1_2_1": e2_pins_ok,
            "e_v2_parent_snaps": e2_snaps,
        },
        "chain2_quota_heterogeneous": {
            "level1_c_persist": r_q_c["stdout"].strip(),
            "level2_e_autonomous_unseen": f"{q_e_pass}/{len(q_cases)}",
        },
        "competing_candidate_conservative_refusal": {
            "result": list(ambig_res),
            "refused_conservatively": ambig_refused,
        },
    }


def main():
    out_dir = EVIDENCE / "eval-run"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    summary = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cli_jar": str(CLI_JAR),
        "cli_jar_sha256": sha256_file(CLI_JAR),
        "spring_jar": str(SPRING_JAR),
        "spring_jar_sha256": sha256_file(SPRING_JAR),
        "jdk_compile_modulith": "27.0.1.1",
        "jdk_runtime": "28-ea",
        "isolation_note": "Out-of-process independent Python evaluator spawning student JARs; same host/filesystem (no OS container jail).",
    }

    summary["a4_modulith"] = evaluate_a4_modulith(out_dir)
    a1237 = evaluate_a3_beans_and_parity(out_dir)
    summary["a1_network"] = a1237["a1_network"]
    summary["a2_extensibility"] = a1237["a2_extensibility"]
    summary["a3_spring_di"] = a1237["a3_spring_di"]
    summary["a7_fda_trace_parity"] = a1237["a7_fda_trace_parity"]
    summary["a5_lifecycle"] = evaluate_a5_lifecycle(out_dir)
    summary["a6_frozen_regression"] = evaluate_a6_frozen_regression(out_dir)
    summary["a8_recursive_composition"] = evaluate_a8_recursive_composition(out_dir)
    summary["parity_per_item"] = a1237["per_item"]

    (EVIDENCE / "EVALUATION_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for k in ["a1_network", "a2_extensibility", "a3_spring_di", "a4_modulith", "a5_lifecycle", "a6_frozen_regression", "a7_fda_trace_parity", "a8_recursive_composition"]:
        print(f"{k:26s} -> {summary[k]['status']}")
    all_pass = all(summary[k]["status"] == "PASS" for k in ["a1_network", "a2_extensibility", "a3_spring_di", "a4_modulith", "a5_lifecycle", "a6_frozen_regression", "a7_fda_trace_parity", "a8_recursive_composition"])
    print("ALL_A1_A8_PASS:", all_pass)
    if not all_pass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
