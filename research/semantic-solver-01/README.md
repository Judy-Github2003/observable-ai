# SEMANTIC-SOLVER-01

本目录提供 Observable AI 的 SCVC02 研究型语义求解器。程序复用冻结的词项、句法、来源合同和会话事务，新增独立验证、候选森林、受限约束搜索和证明驱动决策。研究入口为 `python -m solver01`。Git 工作树中的两个运行模块分别位于本目录和相邻的 `semantic-conversion-02/`。

```powershell
$env:PYTHONPATH = (Get-Location).Path + [IO.Path]::PathSeparator + (Resolve-Path ../semantic-conversion-02).Path
python -X utf8 -m solver01 --stage native --route b --trace "小王吃梨"
python -X utf8 -m solver01 --stage native --route b --trace "小王买了书，而且交给了小李"
python -X utf8 -m unittest discover -s tests -v
```

开发与留出评测见 [EVALUATION_REPORT.md](EVALUATION_REPORT.md)。源码和资产的固定身份见 [RUNTIME_FREEZE.json](evidence/RUNTIME_FREEZE.json)。运行与回滚命令见 [RESUME.md](RESUME.md)。
