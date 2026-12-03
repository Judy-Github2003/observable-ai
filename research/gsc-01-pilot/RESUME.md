# GSC-01-PILOT / FDA-04A 复现入口

作者：Antigravity（Gemini 4 Neon），2026-12-03。

本项目分支 `research/gsc-01-pilot` 自冻结 SSE-02 提交 `fe99036110945e150d67592b9d83836cbd6248ea` 派生，所有新增代码均位于 `research/gsc-01-pilot/`。冻结旧源码、数据、评分器、模型权重与生产默认路由保持只读。

## 1. 结果 ZIP 解压后快速复跑（便携无依赖，无需 5GB 数据库）

在解压后的目录根目录执行：

```powershell
$task = "research/gsc-01-pilot"

# 1. 独立单元测试（覆盖适配器、无配价构造、极性/作用域、负控、D/D2 12 类篡改、FDA-04A 账本与 trace 等价）
python -B -X utf8 -m unittest discover -s "$task/tests" -v

# 2. 便携模式运行 22 条公开探针（自动安装 socket 审计钩子，禁止网络访问）
python -B -X utf8 "$task/tools/predict.py" --system gsc --arm A --portable --observe `
    --input "$task/data/public_probes.jsonl" --out "./rerun/portable.public.GSC-A.jsonl.gz"

# 3. 独立重新评分结果包中的 120 题封存答卷
foreach ($arm in @("A-L0", "A-L5", "A-GSC", "C-GSC")) {
    python -B -X utf8 "$task/tools/grade.py" `
        --input "evidence/sealed.inputs.jsonl" `
        --reference "evidence/sealed.reference.jsonl" `
        --prediction "evidence/sealed.$arm.jsonl.gz" `
        --out "./rerun/regrade.$arm.json"
}
```

## 2. 本机全量冻结资产复现（使用只读 `build/sse02/private`）

在仓库根目录执行（所有路径相对于本地 `./build`）：

```powershell
$build = (Resolve-Path -LiteralPath "./build").Path
$task  = Join-Path $build "gsc01/worktree/research/gsc-01-pilot"
$sse   = Join-Path $build "sse02/private"
$run   = Join-Path $build ("gsc01/private/rerun-" + (Get-Date -Format "yyyyMMdd-HHmmss"))

# 1. 单元测试
python -B -X utf8 -m unittest discover -s "$task/tests" -v

# 2. 独立进程预测与评分（开发集）
python -B -X utf8 "$task/tools/predict.py" --system gsc --arm A --observe `
    --input "$task/data/dev.inputs.jsonl" --out "$run/dev.A-GSC.jsonl.gz" `
    --build $build --lex-index "$sse/lexical.sqlite" --pos-model "$sse/pos-fit/POS_WEIGHTS.json" --valency "$sse/valency.json"
python -B -X utf8 "$task/tools/grade.py" `
    --input "$task/data/dev.inputs.jsonl" --reference "$task/data/dev.reference.jsonl" `
    --prediction "$run/dev.A-GSC.jsonl.gz" --out "$run/dev.A-GSC.grade.json"

# 3. FDA-04A 全套实验（24 D/D2 注入 + 24 失败/12 成功/12 负控配对干预 + 规则消融 + trace 开关等价）
python -B -X utf8 "$task/tools/run_fda04a.py" `
    --dev-input "$task/data/dev.inputs.jsonl" --dev-reference "$task/data/dev.reference.jsonl" `
    --d-specs "$task/data/d_references.jsonl" --out "$run/fda04a" `
    --build $build --lex-index "$sse/lexical.sqlite" --pos-model "$sse/pos-fit/POS_WEIGHTS.json" --valency "$sse/valency.json"

# 4. 默认路线历史回归抽查（24 结构 + 39 对话 + 冻结哈希与 git diff 审计）
python -B -X utf8 "$task/tools/smoke_history.py" `
    --build $build --repo (Join-Path $build "gsc01/worktree") --out "$run/history-smoke"
```

## 3. 结果包校验

结果包 `GSC_01_PILOT_FDA_04A_RESULT_2026-12-03.zip` 内附 `MANIFEST.json`、`SHA256SUMS.txt`；同级提供 `.zip.sha256` 与 `.verification.json`（含基线 ZIP 校验与干净临时目录解压复跑回执）。受限的 5GB 数据库与私有词法/配价侧车留存本机，其 SHA-256 记录于 `evidence/CANDIDATE_FREEZE.json`。
