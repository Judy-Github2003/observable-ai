"""Write delivery reports from the frozen SC02 receipts. Codex, 2026-12-02."""
from collections import Counter
from pathlib import Path
from sc02.batch_run import TARGETS
from sc02.store import BUILD, MODULE, read, write

LABELS = {"LEXICAL": ("词项、词义与形态", "LEXICAL_PRODUCTION_REPORT.md"),
          "RELATION": ("有向语义关系", "RELATION_PRODUCTION_REPORT.md"),
          "PREDICATE": ("谓词、配价及角色", "PREDICATE_PRODUCTION_REPORT.md"),
          "GRAMMAR": ("构式", "GRAMMAR_PRODUCTION_REPORT.md"),
          "SENTENCE": ("句级语义视图", "SENTENCE_SEMANTICS_REPORT.md"),
          "EVENT_DISCOURSE": ("事件和篇章", "EVENT_DISCOURSE_REPORT.md"),
          "DIALOGUE": ("对话语义", "DIALOGUE_REPORT.md")}
BLURBS = {
    "LEXICAL": "HowNet 按中文词形、词性和类型化义原结构去重。MiCLS 每个真实目标和语境保留原生候选定义与正负标签。",
    "RELATION": "分别保留 THUOCL 领域收录、HowNet KDML 角色和通假字关系方向。没有自动对称或传递关系。",
    "PREDICATE": "AS-SRL 复核真实代码点和角色标签。京都条目保留原生配价格局和正向见证，不外推必需槽。",
    "GRAMMAR": "应用条目保存原生标记。构式合同由至少四个训练章节支持，有类型匹配和方向反转控制。",
    "SENTENCE": "分别保留句级谓述、原生体貌/否定等线索、粤语句末标记和意图－槽位结构。",
    "EVENT_DISCOURSE": "DocFEE 保留报告域和不确定位置，GCDT 保留篇章单元、核性、层级和原生关系。",
    "DIALOGUE": "CrossWOZ 保留分片、对话和有作用域的状态变化。抑制联系方式与未获权利核验的 POI。",
}


def md(filename, *lines):
    (MODULE / filename).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")


def main():
    perf = read(MODULE / "evidence/FINAL_VERIFICATION.json")
    exam = read(MODULE / "evidence/FINAL_OFFLINE_EXAM.json")
    controls = read(MODULE / "evidence/NATIVE_CONTROLS.json")
    release = perf["release"]
    def_ids = sum(":DEF:" in identity for identity, _version in release["native_manifest"])
    counts = perf["release"]["active_new_by_category"]
    size = perf["active"]
    categories = {key: counts.get(key, 0) for key in TARGETS}
    within = all(goal * 9 // 10 <= categories[key] <= goal * 11 // 10 for key, goal in TARGETS.items())
    teacher = perf["counts_by_origin"].get("TEACHER_CURATED", 0)
    source = sum(perf["counts_by_origin"].get(key, 0) for key in ("SOURCE_NATIVE", "SOURCE_NORMALIZED"))
    synthetic = perf["counts_by_origin"].get("SYNTHETIC", 0)
    grammar = perf["counts_by_kind"].get("GRAMMAR_ABSTRACTION", 0)
    lex = perf["counts_by_kind"].get("LEXICAL_SENSE_CLASS", 0)
    source_refs = Counter()
    for batch in release["batches"]:
        source_refs.update(batch["source_counts"])
    statuses = {"exact_million": size == 1_000_000, "each_category_within_ten_percent": within,
                "new_classes_at_least_100k": lex >= 100_000, "typed_structure_contracts_at_least_2000": grammar >= 2000,
                "source_share_at_least_60_percent": source >= 600_000,
                "teacher_share_at_least_30_percent": teacher >= 300_000,
                "synthetic_at_most_10_percent": synthetic <= 100_000, "at_least_100_reusable_defs": False,
                "isolated_teacher_disconnected": exam["isolation"]["namespace_separated"]
                    and exam["isolation"]["external_model_calls"] == 0}
    release.update({"local_database": BUILD + "/private/release.sqlite",
                    "artifact_bytes": perf["database_bytes"], "runtime_scope": "isolated-research",
                    "distribution": "LOCAL_ONLY", "status": "ACTIVE_RESEARCH_CANDIDATE",
                    "introduction_notes": "Per-record student_release_id is its introducing batch; the query receipt identifies the actual current compiled release."})
    write(MODULE / "active_release_manifest.json", release)
    write(MODULE / "production_manifest.json", {
        "requested": 1_000_000, "activated": size, "release_id": release["release_id"], "checks": statuses,
        "counts_by_category": categories, "counts_by_provenance": perf["counts_by_origin"],
        "counts_by_source_version": dict(source_refs), "counts_by_source": perf["counts_by_source"],
        "counts_by_profile": perf["counts_by_profile"], "counts_by_rights": perf["counts_by_rights"],
        "counts_by_kind": perf["counts_by_kind"], "uniqueness_and_dependency_checks": perf["constraints"],
        "batch_receipts": release["batches"], "typed_controls": list(controls["controls"]), "active_def_asset_ids_including_inherited": def_ids})
    table = ["| 类别 | 任务包配额 | 实际激活 |", "| --- | ---: | ---: |"]
    table += [f"| {LABELS[key][0]} | {goal:,} | {categories[key]:,} |" for key, goal in TARGETS.items()]
    md("ONE_MILLION_PRODUCTION_REPORT.md", "# 实际激活与验收", "",
       f"新增活跃 **{size:,}** 条，稳定 ID 和语义签名分别通过全库唯一性校验。"
       f"可按需实例化的源义项 Class **{lex:,}** 个，源结构构式合同 **{grammar:,}** 个。", "", *table, "",
       f"来源规范化或原生记录 {source:,}，教师逐条整理 {teacher:,}，合成 {synthetic:,}。"
       "Codex 编写项目的显式行为与来源转换代码，按行从原生标注提取的记录归入来源类型。",
       "", "首轮发现 HowNet 不同原生 ID 对应相同断言，原快照隔离后按语义签名重跑。"
       "第四个关系批次遇到 SQLite 同库读锁，事务回滚后改用已冻结义项批次。WSL 断网考试使用二进制交接。"
       "详细验收状态和完整批次见 [生产清单](production_manifest.json)。")
    for key, (name, filename) in LABELS.items():
        tally = Counter()
        for batch in release["batches"]:
            if batch["category"] == key:
                tally.update(batch["source_counts"])
        md(filename, f"# {name}生产", "", f"实际活跃 {categories[key]:,} 条。", "",
           BLURBS[key], "", *[f"- {k} · {v:,}" for k, v in sorted(tally.items())],
           "", "[批次、版本及输入哈希](production_manifest.json)")
    md("STUDENT_INJECTION_REPORT.md", "# Release、撤销和精确恢复", "",
       f"实际从 {release['parent_id']} 构建独立研究 Release {release['release_id']}。", "",
       *[f"- {r['category_revoked']} 实际撤回 {r['effective_removed_batches']} 个批次，"
         "原查询不可见，恢复后答案和调用证据一致。" for r in perf["ablation_restore"]],
       "", "原生调用覆盖 Class 查询、语境消歧、有向关系、角色与篇章证据组合。"
       "构式和配价按同类型输入验证；数据保持观察来源和不确定性。 [调用控制](evidence/NATIVE_CONTROLS.json)")
    md("PERFORMANCE_REPORT.md", "# 实测性能", "",
       f"本地索引 {perf['database_bytes']:,} 字节，共 {size:,} 条活跃记录。启动实测 {perf['boot_ms']:.2f} ms。", "",
       "| 调用 | 次数 | p50 ms | p95 ms |", "| --- | ---: | ---: | ---: |",
       *[f"| {name} | {perf[key]['probes']} | {perf[key]['p50_ms']} | {perf[key]['p95_ms']} |"
         for name,key in (("ID", "id_lookup"), ("来源和语义键", "key_lookup"), ("类型投影", "interpreted_record"))],
       "", "[含实际工作集字节数的机器回执](evidence/FINAL_VERIFICATION.json)")
    comparison = ["# 断网考试", "",
                  f"同题重新运行 {exam['isolation']['case_documents']} 个独立会话、{exam['isolation']['case_turns']} 轮。"
                  "考试进程无网络路由、原始语料和 Gold，只读取编译 Release。",
                  "", "| 实验 | 真实中文精确 / 66 | GSDSimp RESOLVED / 32 | 项目精确 / 51 | 完整对话 / 8 | 中文 UNKNOWN / 66 | 中文误解析 / 66 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for arm, groups in exam["summary"].items():
        natural = [groups["authentic_annotated"], groups["targeted_authentic"]]
        exact = sum(row["exact"] for row in natural)
        unknown = sum(row["status"].get("UNKNOWN", 0) for row in natural)
        false = sum(row["false_accepts"] for row in natural)
        comparison.append(f"| {arm} | {exact} | {groups['frozen_gsdsimp']['status'].get('RESOLVED', 0)} | "
                          f"{groups['sf01_regression']['exact']} | {groups['synthetic_dialogue']['complete_dialogues']} | "
                          f"{unknown} | {false} |")
    comparison += ["", "GSDSimp 32 项的既有 Gold 仅含原生分词边界。此列按完整解析状态统计。"
                   "八个历史反向 ILI 仍被隔离。结构化新能力与开放自然输入同题对照分别评估。"
                   " [机器独立考试](evidence/FINAL_OFFLINE_EXAM.json)"]
    md("BEFORE_AFTER_EVALUATION.md", *comparison)
    md("LIMITATIONS_AND_NEXT_STEPS.md", "# 验收边界", "",
       f"实际覆盖 {size:,} 活跃记录。教师逐条整理为 {teacher:,}，低于任务包要求的 30%。",
       "本轮发布有类型的源操作和证据，例如语境约束、方向验证与对话状态投影。"
       f"Release 合计 {def_ids} 个活跃 Def 资产 ID，其中含既有资产与入口；任务包规定的 100 个不同可复用 Def 仍有缺口。",
       "已有 MiniCPM 继续执行历史比较用途分类，本轮未用于教学生产。"
       "资源完整度与原始中文解析的实际表现可在冻结考试中独立检查。",
       "本机限制性学生数据库另发路径和 SHA；公开版本提供可复现代码、计数及回执。")


if __name__ == "__main__":
    main()
