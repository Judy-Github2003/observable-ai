# SEMANTIC-CONVERSION-02

接续 PR #9 的显式 A/B 搜索。使用本轮 scvc02 可独立执行，生产默认及历史研究资产使用原路径。三轮研究过程见 rounds/R01 至 R03，计数、失败与判定用 evidence 下的机器回执。

~~~powershell
python -B -m scvc02 --route b --trace --diagnostic '只有小明吃苹果，小红才喝水'
python -B -m scvc02 --route b --session
python -B -W error -m unittest discover -s tests
~~~

运行全来源：在命令上加 --source-db、--source-overlay、--context-overlay，使用 RESUME.md 所列本机路径。输入仅接受原始中文或显式指定的图表达入口。辅助分层干预使用独立的 evaluation/intervene.py，不进入学生正常入口。

[根因](ROOT_CAUSE_REPORT.md) · [来源转换](CONVERSION_REPORT.md) · [递归与状态](COMPOSITION_REPORT.md) · [考试](EVALUATION_REPORT.md) · [性能](PERFORMANCE_REPORT.md) · [续跑](RESUME.md)
