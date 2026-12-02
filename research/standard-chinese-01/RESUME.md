# 复跑和恢复

解压结果 ZIP，执行测试。公开小面板可从内嵌 FR01 下四级归档取出 SL02 的 `sl02-task` 和 `fda-base`。完整运行需要本机冻结资产及训练侧车。以新的输出目录复跑。

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/run.py --build $build --ud-index $trainOnlyIndex --inputs $promptOnly --out $predictions --paired
python -B -X utf8 tools/batch.py --build $build --ud-index $trainOnlyIndex --inputs $promptOnly --out $newBatch --seg-weights parameters/segmentation.fit1.json
python -B -X utf8 tools/grade.py --help
python -B -X utf8 tools/learn_segmentation.py --help
python -B -X utf8 tools/native_regression.py --help
python -B -X utf8 tools/offline_candidate.py --help
```

`--rollback` 关闭新语法桥和多句调用，语法影子结果仍可观察。原 E3/FR01 回放沿用原入口。传入 `--seg-weights` 只改分词路径权重，去掉该选项回到修复未训练。E 判别或其他条件诊断不得作为 A/B 评分。所有逐题证据、labels、gradients 和新封存留在项目本机。已评分封存不能作为下一次独立考试。

[输入与证据摘要](evidence/DATA_AUTHOR_RECEIPT.json) · [独立冻结](evidence/INDEPENDENT_FREEZE.json)
