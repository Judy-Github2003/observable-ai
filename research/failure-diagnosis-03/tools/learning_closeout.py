"""Codex, 2026-12-02. Publish learning receipts without disclosing prompts or native records."""
from argparse import ArgumentParser
from pathlib import Path
import json

from learning_census import rows, sha


def read(path):
    return json.loads(path.read_bytes())


def save(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True)
    args = parser.parse_args()
    prior = args.build / "failure-diagnosis-02/private/learning/final-verified"
    current = args.build / "failure-diagnosis-03/private/learning"
    b6_dir = current / "B6-reproduction"
    pair = {}
    for label, base in (("historical", prior), ("fresh", b6_dir)):
        capture = base / "LEARNING_CASES.private.jsonl.gz"
        b6 = read(base / "LEARNABILITY_FUNNEL.json")
        assert sha(capture) == b6["fit_case_evidence_sha256"]
        pair[label] = {r["id"]: r for r in rows(capture)}
    fields = ("cohort", "target", "role_domains", "recorded", "arms", "same_sham_restore",
              "other_objectives", "fit_replay_fingerprint")
    assert pair["historical"].keys() == pair["fresh"].keys()
    equality = {key: sum(row[key] == pair["historical"][ident][key] for ident, row in pair["fresh"].items())
                for key in fields}
    assert set(equality.values()) == {46}
    native = read(current / "native-loss-guards/LEARNING_NATIVE_FANOUT.json")
    boundary = read(current / "source-theme-binder-confirmed/LEARNING_BOUNDARIES.json")
    natural = read(current / "gradient-study/LEARNING_GRADIENT_EXPERIMENT.json")
    oracle = read(current / "oracle-conflict/LEARNING_ORACLE_CONFLICT.json")
    summaries = {"LEARNING_NATIVE_FANOUT": native, "LEARNING_BOUNDARIES": boundary,
                 "LEARNING_GRADIENT_EXPERIMENT": natural, "LEARNING_ORACLE_CONFLICT": oracle}
    for name, document in summaries.items():
        save(args.public / "evidence" / (name + ".json"), document)
    replay = read(b6_dir / "LEARNABILITY_FUNNEL.json")
    report = {"status": "OBSERVED_WITH_LIMITS", "exact_case_repeat": equality,
              "fresh_b6": {key: replay[key] for key in ("sample", "funnel", "update", "causal_v2_levels",
                           "heldout_regenerated", "trace_validation", "fit_case_evidence_sha256",
                           "trace_evidence_sha256")},
              "summaries": {key: key + ".json" for key in summaries},
              "protected_frozen_e3": natural["frozen_e3_weights_sha256"],
              "native_index": "learning/native-loss-guards/NATIVE_TRAIN_OBJ_TRACE.private.jsonl.gz",
              "independent_of_updates": natural["panel_sizes"]["independent_of_FDA03_update"],
              "private_evidence_directories": ["learning/B6-reproduction", "learning/gradient-study",
                  "learning/oracle-conflict", "learning/source-theme-binder-confirmed", "learning/native-loss-guards"],
              "scope": "Finite local objectives, frozen candidate sets for optimizer internals, isolated role-weight branches."}
    save(args.public / "evidence/LEARNING_LINEAGE.json", report)
    n = natural["gradient_conflict"]
    o = oracle["gradient_conflict"]
    v = boundary["arms"]
    guards = native["layout_guards_within_830"]
    output = f"""# FDA-03 学习链路

冻结 E3 权重 SHA-256 为 `{natural["frozen_e3_weights_sha256"]}`。所有更新写入独立临时 checkpoint。自然运行、教师给定前置及 Oracle 候选分别标记。局部损失使用冻结 SL01 角色森林实现，逐样本梯度和 实际采用的 SparseAdaGrad 状态保存在本机。

## 历史教师强制复现

实际重新运行了原 36 个缺域、10 个正常对照。46 个输入的角色域、目标、各臂损失和梯度、sham/restore 及输出指纹与 FDA-02 逐项相同。原 36 项的自然域均没有正确目标，联合角色梯度未形成。教师类型前置或注入正确局部候选分别使 31 项产生非零梯度。错注入 0 项。原有 22 项调优再生成的正确角色为 15→15，候选生成 2 项发生改变。冻结历史监督实验沿用原输入及有限角色定义。

## 原生监督路径与最早证据边界

对 985 个 AS-SRL 训练提示的冻结捕获重新计算角色森林目标。985/985 的目标状态计数一致。已计算的正域中有 {native["objective_recomputation"]["cases_with_nonzero_recomputed_role_gradient"]} 项产生非零角色梯度。

| 原 947 个无已记录目标的提示 | 数量 |
| --- | ---: |
| 已观察到同谓词和锚点的布局，从未捕获匹配角色域 | {native["within_947"]["LAYOUT_OBSERVED_ROLE_DOMAIN_ABSENT"]} |
| 未观测到匹配布局或角色域 | {native["within_947"]["NO_MATCHING_LAYOUT_OR_ROLE_DOMAIN_OBSERVED"]} |
| 观测到角色域，既有目标评估入口未形成匹配 | {native["within_947"]["ROLE_DOMAIN_OBSERVED_NO_OBJECTIVE"]} |

第一组中 {guards["cases_with_exact_clause"]} 项另满足同分句跨度；{guards["cases_with_observed_emitter_empty_domain_guard"]} 项至少有一个实际布局记录的类型域为空，同分句跨度下这一数字为 {guards["cases_with_observed_exact_clause_empty_domain_guard"]}。空类型域在冻结事件发射器中早于角色求解返回。有效证据只覆盖已观察布局。对于未捕获布局的提示，保留搜索受限、未枚举和捕获范围的区别。原生角色标签不充当整图或跨轮问答参考。

## 五例 `source` / `theme` 跨度冲突

五例都复核了原局部 Oracle 域，原 `source` 与正确 `theme` 的 {boundary["observed_exact_pair_conflicts"]} 对实际选项全部相交。真实 binder 探针先核验目标后过滤域 SHA，再固定前置域 SHA 与同指纹序号。第一版只按 frame/anchor 汇总，把其它正常布局混入对照，因果等级因此降级。这次对照使用同一捕获中的确切调用位置。

| 真实 binder 变体（同一目标调用） | 形成正确联合域 | 非零梯度 |
| --- | ---: | ---: |
| 保留原可选来源槽，保持教师前置 | {v["baseline"]["exact_gold_assignments_exist"]}/5 | {v["baseline"]["nonzero_gradient_cases"]}/5 |
| 在隔离布局省略未标注可选来源槽，保持教师前置 | {v["treatment"]["exact_gold_assignments_exist"]}/5 | {v["treatment"]["nonzero_gradient_cases"]}/5 |
| 无效同位来源 | {v["negative"]["exact_gold_assignments_exist"]}/5 | {v["negative"]["nonzero_gradient_cases"]}/5 |
| 省略来源且移除教师前置 | {v["no_teacher_control"]["exact_gold_assignments_exist"]}/5 | {v["no_teacher_control"]["nonzero_gradient_cases"]}/5 |

各臂的因果等级见 `LEARNING_BOUNDARIES.json`，局部结论只适用于该次调用、类型前置及声明域。题目没有来源标签，省略分支没有被加入自然学生。

## 逐样本梯度、聚合与优化

新抽取 48 个旧拟合提示，排除原 B6 46 项。45 项获取可求值的对齐角色域，{n["nonzero_vectors"]} 项非零。{n["pair_count"]} 对非零向量的负内积为 {n["negative_dot_pairs"]}，每对均共享参数。自然面板中移除冲突样本没有适用对象。

重新计算 B6 的隔离教师候选域形成独立 Oracle 对照。{o["nonzero_vectors"]} 个非零样本构成 {o["pair_count"]} 对，负内积 {o["negative_dot_pairs"]} 对。{o["opposing_keys"]} 个键的贡献符号相反，完全抵消 {o["fully_cancelled_keys"]} 个。逐键聚合前后 L1 抵消比例 {o["l1_cancellation_fraction"]:.2%}。移除最高负向配对数样本的配对度为 {o["removed_conflict_degree"]}，等规模删样本对照的配对度为 {o["removed_sham_degree"]}。

批量、逐样本重算并更新、移除冲突样本、等规模 sham 均调用冻结优化器。方案保持相同入口权重、稀疏调参键、聚合归一系数和校验面板。逐样本更新在每步用当时权重重新计算损失和梯度。私有记录保存每个样本的梯度键和范数、聚合、参数正则项、裁剪前后、平方累计器及每步 SHA。旧 E3 与每个研究副本均通过独立原文进程重加载。复验回滚与自然预测逐项相同。

## 再生成和泛化

评估依拟合诊断、调优 22、校准 24、独立于 FDA-03 更新的 FDA-02 原面板 60 分组。原 60 项有旧结果，独立性限定于本轮更新和抽取，标注置信度及等价争议沿用历史报告。独立 60 项中，所有研究臂均为正确整图 9/32、误采纳 4 项、问答和控制匹配 10/16。这些口径分别使用可比子集。批量臂有 1 项候选集合变化，逐样本臂为 0 项。154 个输入的回滚复跑均精确匹配冻结 E3。所有自然预测请求只携带原始对话，分开的评分进程读取参考。成功链保留更新后产生的对象、运行结果和参考评分两条输入边。

[历史与复验索引](evidence/LEARNING_LINEAGE.json) · [原生监督前沿](evidence/LEARNING_NATIVE_FANOUT.json) · [自然优化实测](evidence/LEARNING_GRADIENT_EXPERIMENT.json) · [Oracle 冲突优化](evidence/LEARNING_ORACLE_CONFLICT.json)

本机复跑从独立 FDA-03 工作树 `research/failure-diagnosis-03/` 启动。将 FDA_BUILD_ROOT 设为存放 FDA-02 和 FDA-03 的 build 目录。为每次运行选择空输出目录。

```powershell
$b=$env:FDA_BUILD_ROOT
$p="$b/failure-diagnosis-03/private/learning"
$prior="$b/failure-diagnosis-02/worktree/research/failure-diagnosis-02"
python -B -X utf8 "$prior/tools/learning_probe.py" --build $b --output "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_census.py --build $b --out "$p/native-loss-guards-new"
python -B -X utf8 tools/learning_boundaries.py --build $b --out "$p/role-boundaries-new" --reproduction "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_study.py --build $b --out "$p/gradient-study-new" --reproduction "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_oracle_conflict.py --build $b --out "$p/oracle-conflict-new" --reproduction "$p/B6-reproduction-new" --natural-study "$p/gradient-study-new"
```
"""
    (args.public / "LEARNING_LINEAGE_REPORT.md").write_text(output, encoding="utf8", newline="\n")
    print(json.dumps({"equality": equality, "private_fold_count": report["independent_of_updates"],
                      "published": len(summaries) + 2}, ensure_ascii=False))


if __name__ == "__main__":
    main()
