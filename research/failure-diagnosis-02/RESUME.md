# FDA-02 复验

## 新目录公开复跑

在本 ZIP 的解压根目录运行。全程可使用 Python 3.11+ 标准库。

```powershell
Expand-Archive -LiteralPath './baseline/SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip' -DestinationPath './baseline/unpacked'
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 -m fda2 trace-check evidence/CROSS_DOMAIN_TRACES.jsonl
python -B -X utf8 -m fda2 replay evidence/CROSS_DOMAIN_REPLAY_HORN.json --fda ./baseline/unpacked/fda-base
python -B -X utf8 -m fda2 replay evidence/CROSS_DOMAIN_REPLAY_INVENTORY.json --fda ./baseline/unpacked/fda-base
python -B -X utf8 -m fda2 coverage
python -B -X utf8 -m fda2 census
```

`trace-back`、`impact`、`explain` 接受 trace 路径和目标对象 ID。对 JSONL 多运行追加 `--run-id`。跨进程显式对象引用可追加 `--related` 指定来源 trace。查阅 [跨域收据](evidence/CROSS_DOMAIN.json) 或 [公开溯源样本](evidence/SEMANTIC_PUBLIC_TRACE.json) 取得对象 ID。

用以下命令验证四种观测模式一致。预测端输入对象只需 `id` 和 `turns`。

```powershell
'{"id":"public-demo","turns":["地图在盒子里。","盒子在教室。","地图在哪里？"]}' | Set-Content -Encoding utf8 ./public-run.jsonl
$frozen='./baseline/unpacked/sl02-task'
python -B -X utf8 tools/semantic_replay.py --sl02-app $frozen --fda ./baseline/unpacked/fda-base --release-manifest "$frozen/RELEASE_MANIFEST.json" --weights "$frozen/sl02/release_weights.json" --inputs ./public-run.jsonl --out ./public-trace-run --paired
```

## 本机完整复跑

以下操作从本轮 `research/failure-diagnosis-02/` 目录运行。每次使用新的输出目录或文件。原 SL02 资产先校验后以只读方式连接。私有文件位置和 SHA 见 [本机索引](evidence/PRIVATE_EVIDENCE_INDEX.json)。各阶段分片可单独运行，`--shard` 为从 0 起算的分片编号。

```powershell
$b='C:/自研逻辑模型/build'
$p="$b/failure-diagnosis-02/private"
$s="$b/semantic-learning-02/private"
$h="$b/failure-diagnosis-01/private"
python -B -X utf8 tools/semantic_replay.py --build-root $b --inputs "$s/release-E3/predict-only/inputs.jsonl" --mode targeted --shards 6 --shard 0 --quota 4 --out "$p/replay-650-s0"
python -B -X utf8 tools/native_study.py --inputs "$h/native/handoff-final.private.inputs.private.jsonl" --members "$h/native/handoff-final.private.execution.private.jsonl" --out "$p/replay-B2.jsonl.gz" --report "$p/replay-B2.json"
python -B -X utf8 tools/composition_study.py --output "$p/replay-B3.jsonl.gz" --report "$p/replay-B3.json"
python -B -X utf8 tools/dialogue_study.py --custody "$h/dialogue/run03" predict --output "$p/replay-B5.jsonl.gz"
python -B -X utf8 tools/dialogue_study.py --custody "$h/dialogue/run03" grade --predictions "$p/replay-B5.jsonl.gz" --report "$p/replay-B5.json" --private-assessments "$p/replay-B5-graded.jsonl.gz"
python -B -X utf8 tools/learning_probe.py --build $b --output "$p/replay-B6"
```

历史功能对照、定位和分级评分应在预测完成后运行。诊断模板和新分级参考保持私有。纯公开复跑不会使用历史父库和受限标注。来源编译、学习和语义采集的详细命令见各报告。对比 E0 通过 `--arm E0`，对比冻结 SL01 通过 `--arm stock`。关闭 v2 采集使用 `--mode off`，切回原始运行体使用随包的历史 ZIP。移除本轮研究分支无需重置任何历史工作树。
