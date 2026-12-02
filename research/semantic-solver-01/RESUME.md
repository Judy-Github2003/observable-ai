# RESUME

- 冻结运行代码 `0e46796455a841eb561e1a66586f46f246a3744e`。Git 基线为 PR #10 的 `0dd06b1bce68ab4f7430154018fb59034387aea4`。实验分支 `research/semantic-solver-01`。
- 本机资产在 `build/semantic-content-02/private/release.sqlite`、`build/semantic-conversion-01-v2/private/source_contracts.sqlite` 和 `build/semantic-conversion-02/private/micls-context-r02.json`。哈希见 `evidence/ASSET_INTEGRITY.json`。调用方需传自己的本机路径，程序以只读方式打开。
- `evaluation/replay.py run --mode native --route b --input <input.jsonl> --output <new-private-answers.jsonl> --source <release> --overlay <contracts> --context-overlay <micls>`。运行进程只读题面。另启 `score --reference <reference.jsonl> --answers <private-answers.jsonl> --output <report.json>`。评分投影沿用冻结基线的严格口径。
- `--mode baseline` 运行原 SCVC02。 `proof`、`forest`、`csp`、`recursive` 和 `native` 切换研究机制。历史精确轮次可按 `rounds/ROUND_LEDGER.json` 的 commit 在单独工作目录恢复。
- 原始输出、封存题面与 gold 留在本机 `build/semantic-solver-01/private`。独立留出已用于冻结后的评测，后续设计使用开发集，正式新验证另建密封集。
- 不需要迁移数据或写入历史 Release。恢复正式使用时选择原 SCVC02 入口。旧主仓库工作树的用户变更和历史分支均保留。
