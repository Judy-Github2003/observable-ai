# SEMANTIC-LEARNING-01

Observable AI 的显式语义学习研究。当前学生候选为冻结 W1 加 R05 转换合同，状态为研究复核。入口 `sl01` 使用 SS02 的 A/B 搜索与证明边界、SS01 的语义验证器以及 SCVC02 的转换引擎。本轮权重实际参与角色绑定、跨度保留、构式拼接和根排序。学生只处理显式数据与代码，训练和评测参考通过独立工具读取。

## 从结果 ZIP 运行

Windows PowerShell，Python 3.12。先在解压目录中进入 `research/semantic-learning-01`。

```powershell
$env:PYTHONPATH = @('../semantic-solver-02', '../semantic-solver-01', '../semantic-conversion-02', '../semantic-conversion-01/benchmark') -join [IO.Path]::PathSeparator
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 -m sl01 --knowledge --route b "小王吃梨"
python -B -X utf8 -m sl01 --knowledge --route b "小红把苹果放进盒子。" "盒子在教室。" "苹果在哪里？"
python -B -X utf8 -m sl01 --route b --strict "小王吃梨"
```

`--checkpoint` 选择保存的权重与优化器快照。CLI 默认加载随包冻结 W1，可以按 `--help` 使用全零与单阶段开关。来源加载与转换合同由独立开关控制。随包可以复跑基本例、问答和测试。完整数据复验需要本机授权源，SHA 见 [RELEASE_MANIFEST.json](RELEASE_MANIFEST.json) 和 [来源哈希回执](evidence/ASSET_INTEGRITY.json)。

[研究报告](EVALUATION_REPORT.md) · [复跑及继续工作](RESUME.md) · [轮次账本](rounds/ROUND_LEDGER.json) · [封存证据](evidence/SEALED_PAIRED.json)
