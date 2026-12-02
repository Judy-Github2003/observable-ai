# FDA-01 复跑与继续研究

FDA 研究基线来自 PR #13 头提交 `684e8873d9e89c06ccf3fd662ee88c5b0e9331f7`。实际 SL01 冻结运行体 `4124ac5a6c02c5b6a6d704c931a602df9872c003`。正式复跑校验 53 个运行文件、W1 原始权重以及三项源资产散列。历史开发 W1 同权重且关闭 R05。冻结历史采用 W1 加 R05。工作区可能只有 Windows 换行变体，逐字节核验取自 SL01 的冻结快照，图干预附正常化对照。文件版本、预算、根候选的可见范围和证据收据共同确定本轮分母。

## 新目录运行

结果 ZIP 根目录的 `fda-task/` 包含本轮程序，`frozen/` 含版本固定的源文件、权重和原始运行清单。解压后在 `fda-task/` 运行。命令写出的目录需为新路径。

```powershell
$env:FDA_RUNTIME_RESEARCH = (Resolve-Path '../frozen/research').Path
$env:FDA_RUNTIME_CHECKPOINT = (Resolve-Path '../frozen/checkpoint.json').Path
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 -m examples.cross_domain_demo
python -B -X utf8 -m fda --help
python -B -X utf8 tools/run_live.py --research ../frozen/research --manifest ../frozen/FROZEN_REPLAY.json --checkpoint ../frozen/checkpoint.json --inputs examples/public_requests.jsonl --out public-case-check --run public --knowledge --historical-trace --pairs
```

## 本机历史诊断

工作区上的固定路径以 `$build = 'C:/自研逻辑模型/build'` 表示。`$snapshot` 为 `$build/semantic-learning-01/private/custody/replay_candidate`，`$source` 为 `$build/semantic-content-02/private/release.sqlite`，`$overlay` 为 `$build/semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite`，`$context` 为 `$build/semantic-conversion-02/private/micls-context-r02.json`。私有答卷与详细 trace 输出到独立目录。使用 `--help` 核对每个 CLI 参数。

```powershell
$sl = "$build/semantic-learning-01/private"
$history = "$sl/custody/frozen"
$fixed = @('--research',"$snapshot/snapshot/research",'--manifest',"$snapshot/FROZEN_REPLAY.json",'--source',$source,'--overlay',$overlay,'--context-overlay',$context,'--checkpoint',"$snapshot/stage/checkpoint.json",'--historical-trace')
python -B -X utf8 tools/run_live.py @fixed --inputs "$history/inputs.jsonl" --run historical --knowledge --pairs --cap 600 --out $newCapture
python -B -X utf8 tools/diagnose_live.py --research .. --replay $newCapture --reference "$history/references.jsonl" --reference-manifest "$history/PUBLIC_CUSTODY.json" --historical-answers "$snapshot/answers.jsonl" --out $newDiagnosis
python -B -X utf8 tools/run_live.py @fixed --inputs "$sl/development/prompts.jsonl" --run dev --budget 768 --cap 260 --out $newDevCapture
python -B -X utf8 tools/diagnose_live.py --research .. --replay $newDevCapture --reference "$sl/development/labels.jsonl" --reference-manifest ../semantic-learning-01/evidence/DEVELOPMENT_MANIFEST.json --out $newDevDiagnosis
```

挑战复跑先从原 `legacy-challenge/input.jsonl`（SHA-256 `33dd57a2ac98d9ef5c034e3313a7195684abc165fb3260bea71e107f1058894a`）以冻结顺序输出 `id` 和 `turns` 两列的 JSONL。`run_live.py` 使用候选配置 B、2048、cap 500。`diagnose_live.py --challenge` 复用原 `legacy-challenge/reference.jsonl`、`evidence/GRAPH_CENSUS.json` 和 `private/historical-600/candidate.jsonl`。图四格和对话完整命令分别见专项报告。原生依次运行 `audit_native.py`、170 个输入的 `run_live.py`、`score_native.py`、`native_handoff.py`。`audit_native.py` 的历史输入和标签来自 `semantic-conversion-01-v2/private/frozen-exam/main_dev.*.jsonl`，原生源来自 `semantic-resource-02/private/downloads/AS-SRL/`。

原始逐题索引 `build/failure-diagnosis-01/private/CAUSE_EVIDENCE.jsonl` 以分片路径、行号和文件 SHA 链接证据。私有清单、三模式回执和报告提供精确分母。公开报告没有原数据、金标与逐题输出。主因证据不足的情况继续使用 `UNLOCALIZED`。移除或关闭 FDA 适配器后按冻结 SL01 入口运行。下一轮问题和验收点见 [研发优先级](RESEARCH_PRIORITY.md)。
