# 复跑与继续研究

冻结运行时 `4124ac5a6c02c5b6a6d704c931a602df9872c003`，最终候选 W1，原始 SS02 `cdfe43a2c043197383927130290f757560634817`。以 [冻结清单](RELEASE_MANIFEST.json) 校验文件和输入。支线 W2/W3 与优化器状态在 `rounds/checkpoints/`，试验前可创建新的研究分支。保留本轮新封存为已曝光评估，未来调整仅用开发数据，下一次独立能力结论另封新样本。

## 复跑公开路径

见 [README.md](README.md) 的无源 CLI。保持已有工作树，使用兼容的独立实验工作树或新解压目录。所有捕获输出参数指向新的目录。下列为任务目录内运行的模板，变量以本机只读路径替换。

```powershell
python -B -X utf8 evaluation/capture_live.py many --prompts $devPrompts --source $releaseDB --overlay $sourceContracts --context-overlay $micls --route b --budget 768 --beam 16 --roots --output $w0Capture
python -B -X utf8 evaluation/fit_live.py --capture $w0Capture --labels $devLabels --report $fit0 --checkpoint-out $w1
python -B -X utf8 evaluation/capture_live.py many --prompts $devPrompts --source $releaseDB --overlay $sourceContracts --context-overlay $micls --route b --budget 768 --beam 16 --roots --checkpoint $w1 --output $w1Capture
python -B -X utf8 evaluation/fit_live.py --capture $w1Capture --labels $devLabels --checkpoint-in $w1 --checkpoint-out $w2 --previous $caseIndex0 --report $fit1
```

W2 后同样从原文重放，W3 拟合切换 `--objective risk`，随后重放 W3 并生成只评估报告。新合同由 `--knowledge` 启用，W0–W3 对照均在 R05 合同关闭时完成。支持数、步长、正则和上界见 [训练账本](TRAINING_LEDGER.json)。独立评估前冻结源码与权重，在不同进程运行 `evaluation/run_frozen_sl01.py`，再交 `evaluation/score_frozen.py` 和 `evaluation/paired_sl01.py`。可用 `evaluation/stage_offline_probe.py --help` 重建 WSL 输入，按受控本机环境执行已归档的历史隔离入口。

## 本机持久证据

Observable AI 项目根目录下 `build/semantic-learning-01/private` 保存原始私有证据。开发原文及标签位于 `development`，拟合、采集分片和逐题配对存于 `training`。新封存、预测及测试者受限材料位于 `custody`。历史重放、来源关断恢复及内核隔离日志见各相邻目录。公开归档保留散列、请求数、协议和可运行工具。

继续工作的优先顺序取自本轮观测。先在开发数据补谓词在正确作用域路径上的生成，再定位合法对话前提与问句怎样同时进入会话推导，随后用固定覆盖和相同预算复验校准。同时修复历史 600 新增 55 个误采和旧 39 问的 16 个更正未生效回归。后者需要同时保住第一轮合法前提和更正的召回。单项知识收益需重测复原。局部梯度能够在实际角色森林运行，原生 AS-SRL 拟合缺少匹配域，需要先扩展对齐再测原生监督增益。若需要回滚研究候选，可用父版 SS02，或独立使用零偏移与四个阶段开关做对照。
