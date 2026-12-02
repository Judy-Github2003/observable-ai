# 复跑与断点

直接从解压目录执行单元测试。归档验证工具会用新临时目录和内嵌 FDA-02/SL02 冻结资产独立重跑三轮四模式公开对话。完整本机复验依赖项目 build 下现有历史数据，先核对哈希。

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/audit_baseline.py --build $build --out $baselineReceipt
python -B -X utf8 tools/index_private_evidence.py --build-root (Join-Path $build 'failure-diagnosis-03')
python -B -X utf8 tools/run_opportunities.py --build-root $build --fda02 $unpackedFDA02 --inputs evidence/PUBLIC_PROBES.jsonl --out $newReplay --paired
python -B -X utf8 tools/expressibility_probe.py --help
python -B -X utf8 tools/knowledge_replay.py --help
python -B -X utf8 tools/learning_closeout.py --help
python -B -X utf8 tools/meta_tamper.py --help
```

`$build` 指项目 build 目录，`$unpackedFDA02` 指已核验并解压的 FDA-02 根，`$newReplay` 必须是新的结果路径。知识和学习各自报告保存完整命令与证据输入分类。全量反事实须先生成 prompt-only 输入、冻结预测后再运行 grader。仅参考阶段可以读取标签。查看工具的 `--help` 可显式传入 frozen app、Release manifest、overlay、权重等，以便离开本机重跑公开材料。

按以下顺序恢复研究，仍在独立 worktree 中执行。

1. 从公开目录复验脚本与证据哈希、检查运行时版本和四模式功能投影。
2. 从本机私有索引恢复分片及原生标注探针。完整 private 只在项目本机，公开报告给出了路径类别及索引 SHA。
3. 给 A/joint、异常和状态恢复增加独立的算子边界见证，用 FDA 自身故障考试验证双方不会共同漏记。
4. 先对可比原始事务或版本迁移增加 source-to-consumer 主键。缺失历史事务应留下不可复现状态。
5. 在真实原生语句上优先收集观察到的角色空域、范围不一致和来源/主题冲突。在固定数据拆分下复验学习。保持教师探针、自然成功和独立留出三条账本。

[私有证据索引的公开收据](evidence/PRIVATE_INDEX_RECEIPT.json) · [执行账本](evidence/RUN_LEDGER.csv)
