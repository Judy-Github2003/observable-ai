# SL02 复跑和续作

分支 `research/semantic-learning-02` 从核验后的 PR #14 `bcbac8388698be671bc51d8afce1939fbc3afba6` 派生。候选运行提交、权重、来源覆盖及私有独立输入哈希见 `RELEASE_MANIFEST.json`。FDA 1.0.0 和真正冻结的 SL01 `4124ac5a6c02c5b6a6d704c931a602df9872c003` 保留。独立考试结果不参与本轮参数或规则选择。

## 公开运行

将结果 ZIP 解压到新目录。在 `sl02-task/` 中用 PowerShell 运行。`fda-base/` 已携带校验过的 FDA 源码、冻结 SL01 和比较器依赖。

```powershell
$env:SL02_FDA_EXTRACT=(Resolve-Path '../fda-base').Path
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 -m sl02 --fda $env:SL02_FDA_EXTRACT --arm ABCD --weights sl02/release_weights.json --session '地图在盒子里。' '盒子在教室。' '更正，盒子在办公室。' '地图在哪里？'
```

`--arm stock` 回到同资产的冻结 W1+R05，只加载原程序。`--arm A|B|C|D|AB|ABC|ABCD` 可按功能对照。选项 `--observation off|counters|full` 控制 FDA 采集。移除 `--weights` 使用未训练的 SL02 合同。移除 `--source-overlay` 移除本轮原生见证附着，stock 对照仍保留原有 R05 及原生库。所有配置以新进程和空会话比较，可以按散列回滚到旧签名。历史场景保持本机私有。

## 完整本机调用

```powershell
$build='C:/自研逻辑模型/build'
$sl="$build/semantic-learning-02"
$src="$build/semantic-content-02/private/release.sqlite"
$srcOverlay="$build/semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"
$ctx="$build/semantic-conversion-02/private/micls-context-r02.json"
$reviewed="$sl/private/b/expanded/reviewed_mappings.json"
$fixed=@('--fda',"$sl/ref-fda",'--source',$src,'--overlay',$srcOverlay,'--context-overlay',$ctx,'--source-overlay',$reviewed)
python -B -X utf8 tools/run_research.py @fixed --arm ABCD --weights sl02/release_weights.json --historical-trace --inputs $promptOnly --out $newPredictions --run replay
```

开发监督使用 `prepare_training.py` 准备原始 4,004 条图及官方 AS-SRL 的 train/dev 角色参考。`--training-capture` 保存局部候选，`train_local.py` 单独读取参考。`train_local.py --previous` 从指定权重连续更新，更新后按原始文本生成新的预测文件。`select_checkpoint.py` 应在任何新考试预测前运行。大小不适宜的私有源库、证据原始行与试卷未打包，见资产 SHA 和本机 `private/` 路径。

AS-SRL 和 UD 编译命令见 [原生报告](NATIVE_SOURCE_REPORT.md)。D 的测试和原 FDA 压力计划见 [会话报告](COMMITMENT_REPORT.md)。`tools/offline_sl02.py` 支持从已提交 Git blob 在 WSL2 的隔离网络与只读 chroot 中验证准确权重。`tools/package_sl02.py` 从精确 Git 历史归档公开部分并执行新目录复验。参数实际例子可用相应 `--help` 查看。正式研发优先复测候选召回、短语类型证据、复杂作用域与会话两个前置条件，保留当前影子研究模式。
