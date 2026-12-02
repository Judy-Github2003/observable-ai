# 复跑及恢复边界

从结果 ZIP 解压出的目录执行单元测试。归档 verification 中记录了在干净目录重新解开 FDA-03、FDA-02 及 SL02，重载 B-v2 并实际运行公开自然输入的收据。包含完整历史面板的复跑需要本机未移动的冻结资产。

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/prepare_panels.py --build $build --out $panel
python -B -X utf8 tools/prepare_extra.py --build $build --out $extraPanel
python -B -X utf8 tools/replay.py --build $build --inputs $promptOnly --out $newArmDirectory --arm B --profile native
python -B -X utf8 tools/replay.py --build $build --inputs $promptOnly --out $restoredOutput --arm B-off --profile native
python -B -X utf8 tools/grade_native.py --help
python -B -X utf8 tools/grade_sealed.py --help
python -B -X utf8 tools/grade_history.py --help
python -B -X utf8 tools/offline_candidate.py --help
```

`$build` 是项目本机 build 路径，输出须指向新目录。自然公开运行使用 `--profile natural`，独立角色考试使用 `local-exam` 保留局部候选证据。标签严禁作为预测参数传给引擎。所有修补只复制 staged app，移除补丁由 B-off 入口重新构造冻结 E3。

最终候选已在独立留出前冻结。174 条留出已经曝光，下一轮调试使用 549 中的开发病例，并创建新的角色跨度持有者和补语面板。原生真实未解的 SVO 复合地点、机构/人物/全名跨度、限定词和补语的组合作为下一轮优先领域。再次满足正域净增阈值后才比较局部学习三态。

[R0 预登记](PRE_REGISTRATION.json) · [证据托管收据](REFERENCE_CUSTODY.json)
