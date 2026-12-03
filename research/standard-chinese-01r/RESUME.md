# STCN01R / SSE-01 复跑与恢复

固定任务来源为 [GitHub 任务提交](https://github.com/Judy-Github2003/observable-ai/blob/86d61b1dd96b5afab7fc924c6854fac5412da1a0/START_HERE.md)。研究分支 `research/standard-chinese-01r` 从 STCN01 的 `197446832a72e1c8a9f5ff827650d92041936b02` 派生。使用 [CANDIDATE_FREEZE.json](evidence/CANDIDATE_FREEZE.json) 核验考生源码、权重及封存输入摘要。结果文件名为 `STANDARD_CHINESE_01R_SSE_01_RESULT_2026-12-03.zip`。

独立验收以 [INDEPENDENT_ACCEPTANCE.md](evidence/INDEPENDENT_ACCEPTANCE.md)、[A_GRADE.json](evidence/A_GRADE.json)、[B_GRADE.json](evidence/B_GRADE.json) 及 [FDA_SUMMARY.json](evidence/FDA_SUMMARY.json) 为准。完整本机复验需冻结 E3 只读资产、历史工作区及词性侧车。公开包包含代码、复核清单和许可允许公开的证据。便携公开测试模拟词汇覆盖较窄的运行，成绩另列。接口与来源详见 [R5_INTERFACE_AND_ASSETS.md](R5_INTERFACE_AND_ASSETS.md)。

## 公开冒烟与测试

在项目当前布局运行以下 PowerShell 命令。使用重新命名的 `$replay` 存放新输出。

```powershell
$build = (Resolve-Path -LiteralPath './build').Path
$candidate = Join-Path $build 'stcn01r/worktree/research/standard-chinese-01r'
$replay = Join-Path $build ('stcn01r/replay-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $replay | Out-Null

python -B -X utf8 -m unittest discover -s "$candidate/tests" -p 'test_*.py' -v
python -B -X utf8 "$candidate/tools/predict.py" --input "$candidate/examples/public_inputs.jsonl" --out "$replay/public.portable.A.jsonl.gz" --portable --arm A
python -B -X utf8 "$candidate/tools/predict.py" --input "$candidate/examples/public_inputs.jsonl" --out "$replay/public.live.A.jsonl.gz" --build "$build" --arm A --observe
```

预测保存 GZIP JSONL 和 `.receipt.json`。其中 `raw_text` 是传入文本。直接运行便携源码时保留冻结 `research/standard-chinese-01` 源码的同层目录结构。主链不需要 Ollama、MiniCPM 或外部语义服务。

## 诊断臂和显式学习

以下命令用开发题和独立的 D/D2 注入题复验 FDA。输出目录应为新目录。C 加参考 POS；D 编译独立全树并直接准入，D2 对有效树篡改跨度验证拦截；E 注入核心对象隔离归约。D 的参考对象编译失败与准入失败分别记录。`--direct` 使用 `data/development.direct.jsonl`，`--public` 使用 `examples/public_inputs.jsonl`。

```powershell
python -B -X utf8 "$candidate/tools/causal.py" --build "$build" --input "$candidate/data/development.inputs.jsonl" --reference "$candidate/data/development.reference.jsonl" --public "$candidate/examples/public_inputs.jsonl" --direct "$candidate/data/development.direct.jsonl" --out "$replay/fda"
python -B -X utf8 "$candidate/tools/learn.py" --build "$build" --input "$candidate/data/development.inputs.jsonl" --reference "$candidate/data/development.reference.jsonl" --out "$replay/learning"
```

重建诊断 E 的对象时，谓词需给出 `id`、`head`，并提供与原词对齐的 `head_index`、`head_span` 或显式已审 `sense_candidates`。归约读取与角色绑定一致的 `role_mentions`。对「小张」给出经独立审查的 `person` 角色类型。以 [test_core_reduction.py](tests/test_core_reduction.py) 的归约关闭与恢复用例核对独立调用。把正确 core 注入后仍缺失 Sense 来源的情况记为候选证据不足。

## 隔离考试与独立评分

题面及答案放在分离文件中。封存集冻结及分层文档见 [data/README.md](data/README.md)。复跑优先使用历史收据锁定的输入和权重，不读取标注生成预测。`offline.py` 以 WSL 内核隔离转运，校验运行时和白名单包后把净化的 A/B 输入送入 guest。B 的学生请求仅保留 `id`、`text`。评分在预测完成后执行。先依据对应最终隔离收据选择实际权重；从本机 `private/panels` 取题面与参考，并核对冻结摘要。

```powershell
$panels = Join-Path $build 'stcn01r/private/panels'
$sealed = Join-Path $panels 'sealed.inputs.jsonl'
$reference = Join-Path $panels 'sealed.reference.jsonl'
$isolation = Join-Path $replay 'isolated'
Get-FileHash -Algorithm SHA256 -LiteralPath $sealed,$reference

python -B -X utf8 "$candidate/tools/offline.py" --build "$build" --input "$sealed" --seg-weights "$candidate/evidence/SEGMENTATION_WEIGHTS.json" --out "$isolation"
python -B -X utf8 "$candidate/tools/grade.py" --input "$sealed" --reference "$reference" --prediction "$isolation/A.prediction.jsonl.gz" --out "$replay/A_GRADE.json"
python -B -X utf8 "$candidate/tools/grade.py" --input "$sealed" --reference "$reference" --prediction "$isolation/B.prediction.jsonl.gz" --out "$replay/B_GRADE.json"
```

该隔离命令使用经过开发集选择并已冻结的 B 分词权重。省略 `--seg-weights` 可比较原 STCN 权重。`INPUT_PINS.json` 及 guest `.receipt.json` 记录冻结权重实际进入进程的版本。隔离成绩、宿主臂对照和便携冒烟分别记录。

## 历史默认路径

STCN01 的 770 项结构与 39 项对话沿用冻结 E3 的默认 `natural` 评估路线。下面的复跑先生成新的 E3 答卷，再按原评分器和原冻结答卷逐项比对。

```powershell
$prior = Join-Path $build 'fda-repair-01/private'
$priorTools = Join-Path $build 'fda-repair-01/worktree/research/fda-repair-01/tools'
python -B -X utf8 "$priorTools/replay.py" --build "$build" --inputs "$prior/extra-panels/history770.prompts.jsonl" --out "$replay/legacy770-replay" --arm E3 --profile natural --shards 4 --workers 4
python -B -X utf8 "$priorTools/replay.py" --build "$build" --inputs "$prior/legacy39/PROMPTS.private.jsonl" --out "$replay/legacy39-replay" --arm E3 --profile natural --shards 4 --workers 4
python -B -X utf8 "$candidate/tools/history.py" --build "$build" --operations "$replay" --out "$replay/HISTORICAL_REGRESSION.json"
```

旧题逐项等价见 [HISTORICAL_REGRESSION.json](evidence/HISTORICAL_REGRESSION.json)。保留原始路由，SSE 研究入口和 STCN01 名词提议均独立，不参与该基线。

## 检查与后续边界

- 使用交付 ZIP 的 SHA-256 发布收据、内容 SHA 清单与 CRC 复验包，再在新目录运行便携测试。历史冻结 ZIP 不作为新输出目录使用。
- 复现实验失败时保留原输入及权重散列、失败日志、预测回执和评分差异。先定位词法、规则覆盖、候选留存、配价、准入与评分口径，再选择最小干预。
- 未通过指标保持原阈值。后续优先用新的独立书面语句与更细作用域标注复核真实泛化，再针对错误 POS、修饰范围和仍未审查的高频义项继续补合同。封存题可以归为公开历史回归，新尝试要重新冻结留出。
