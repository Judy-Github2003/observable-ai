# RESUME

- 运行冻结点为 `0d9d49a5ccd496ed7506dea767534c54096de4ae`，权重文件 `solver02/weights.json`。 [内容哈希](RELEASE_MANIFEST.json)
- 继承 PR #11 的本机 Git 点 `1a855047e7f4d06665fb0da03facd849741555e1`。六轮精确回滚点见 `rounds/ROUND_LEDGER.json`。用独立 worktree 从相应提交复跑。
- 只读库在项目根的 `build/semantic-content-02/private/release.sqlite`、`build/semantic-conversion-01-v2/private/source_contracts.sqlite`、`build/semantic-conversion-02/private/micls-context-r02.json`。
- 使用 `evaluation/replay.py --arm hybrid --weights <frozen-weights> --input <only-prompts.jsonl> --output <new-private-answers.jsonl> --source <release> --overlay <contracts> --context-overlay <micls>`。准备角色数据只读，预测进程不接收 gold。
- 使用 `evaluation/metrics.py --reference <reference.jsonl> --answers <private-answers.jsonl> --output <new-report.json>`。旧源数据和本轮封存留在本机 private。开发优化另启 `evaluation/fit.py`，只传实际开发三元组。
- 消融可通过 `evaluation/ablations.py` 和研究 CLI 入口复查。没有外部模型依赖。独立结果未用于改动冻结代码和权重。下一次封存需要不同样本。
