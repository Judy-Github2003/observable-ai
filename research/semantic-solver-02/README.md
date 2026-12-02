# SEMANTIC-SOLVER-02 · 显式连续语义求解

本目录在冻结的 SCVC02 和 SS01 之上提供研究型求解器。运行时从实际词项、谓词、构式、角色与来源证据取得局部量，应用有界加权角色搜索和多样化保留，再按全图因素给出首选、歧义或部分解释。严格证明入口和会话事实权限独立。

```powershell
$env:PYTHONPATH = (Get-Location).Path + [IO.Path]::PathSeparator + (Resolve-Path ../semantic-solver-01).Path + [IO.Path]::PathSeparator + (Resolve-Path ../semantic-conversion-02).Path
python -B -X utf8 -m solver02 --mode hybrid "小王吃梨"
python -B -X utf8 -m solver02 --mode hybrid "小红把苹果放进盒子。" "盒子在教室。" "苹果在哪里？"
python -B -X utf8 -m solver02 --mode strict "小王吃梨"
python -B -X utf8 -m unittest discover -s tests -q
```

本机完整来源通过 `--source`、`--overlay`、`--context-overlay` 传入。无来源运行可复现教师词项机制。由 `RELEASE_MANIFEST.json` 固定源代码与权重。 [评测](EVALUATION_REPORT.md) · [评分和优化](SCORE_AND_LOSS_REPORT.md) · [记忆](MEMORY_AND_PROJECTION_REPORT.md) · [恢复](RESUME.md)
