# SEMANTIC-CONTENT-01

复用 SF01 的学生、GE03 Chart、EM01 原生 Manifest / Release / Invocation 和 OA-AES。新工件在本模块中独立生产。运行时从只读显式 Class 和 Grammar 执行，无外部模型服务。研究入口为 `sco.runtime`。

## 运行

在本目录执行。三个路径分别指向实际冻结的 Chart、Memory 和本机授权处理后的 COW/OMW 派生词库。词库及源资料不随公开归档分发。

```powershell
python -X utf8 -m sco.runtime --chart "C:/自研逻辑模型/build/grammar-engine-03/worktree/experiments/grammar-engine-03/student" --em01 "C:/自研逻辑模型/build/executable-memory-01/worktree/experiments/executable-memory-01/prototype" --lexicon "C:/自研逻辑模型/build/semantic-content-01/private/lex-batch-0003" "小王保护了动物。"
```

使用 `--lookup-source COW-1.1` 做来源限定查询，用 `python -X utf8 -m unittest discover -s tests -v` 做机制测试。用 `tools/evaluate.py --help` 查看断源评测参数。评测需要本机已有冻结的语料与答题键，并只把自然文本请求与学生 Release 传给隔离进程。语料源和 gold 留在宿主。

- [已有资产核验](CURRENT_INVENTORY.md) · [许可与复用](SOURCE_REUSE_REPORT.md)
- [生产清单](production_manifest.json) · [学生注入](STUDENT_INJECTION_REPORT.md) · [真实输入评测](REAL_INPUT_EVALUATION.md)
- [阶段目标与实际缺口](PRODUCTION_REPORT.md) · [同捆发布回执说明](SYNC_RECEIPT.md)

原始工件、私有考试、第三方全文及词典批量衍生物留在本机。公开交付包含可运行代码、可分享的自编谓词与 Grammar、生成器、验证清单及聚合证据。
