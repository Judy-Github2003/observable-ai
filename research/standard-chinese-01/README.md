# STANDARD-CHINESE-01

可运行的标准中文研究候选，状态 **PARTIAL**。原文加词边界、纯原文、条件词性和句法输入走单独受控入口。学生从词法候选构造语法森林，把实际句法跨度交给冻结 SL02 角色求解、验证、采纳、会话与表达。常规预测使用显式代码和本机知识源。

自主词格使用第一轮学习权重。其依据是事前固定 UD 调优集的边界 F1。旧研究与生产继续使用各自原有入口。

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/run.py --help
```

[评估](EVALUATION_REPORT.md) · [复跑](RESUME.md) · [未达门槛与下一步](LIMITATIONS_AND_NEXT_STEPS.md)
