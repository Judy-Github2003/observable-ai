# SEMANTIC-CONVERSION-01 V2.0

一个只读、纯显式的 Observable AI 研究 Release。A 为结构驱动、B 为谓词和类型约束驱动，联合臂分别运行二者后合并等价候选。C 从语义图生成受控现代中文。历史入口、学生默认路线和 SC02 的完整快照保留在原路径。

## 可复现入口

需要 Python 3.11 或更新版本。进入本目录后使用以下命令。

~~~powershell
python -m scv2 --route a --trace '小明把苹果吃了'
python -m scv2 --route b --trace '苹果被小明吃了'
python -m scv2 --route joint --trace '如果小明吃苹果，那么小红喝水'
python -m scv2 --ir <graph.json>
python -m scv2 --route b --session
python -B study.py
python -B -m unittest discover -s tests
~~~

在交互会话中逐行输入中文。例如先输入「小明吃苹果」，再输入「小明吃什么」。`--trace` 展开候选和拒绝原因。完整研究入口可附加 `--source-db` 与 `--source-overlay`，路径见下方。

## 学生使用的本机资料

- 历史 SC02 完整索引 `C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite`。
- 本轮编译覆盖索引 `C:/自研逻辑模型/build/semantic-conversion-01-v2/private/source_contracts.sqlite`。
- 考试题面、答案、金标和复验工作区保存在本轮 build/private。来源索引与金标按许可留在本机。源码、编译脚本、来源映射、哈希和聚合回执可复验。

~~~powershell
python compile_sources.py --help
python source_study.py --help
python benchmark/freeze.py --help
python benchmark/run.py --help
python benchmark/score.py --help
python benchmark/offline.py --help
~~~

学习资产由教师显式编写和验证。学生的语义运行不连接模型或外部语义服务。输出中的会话主张只存在于当次会话，不写世界事实，也不能发起外部动作。
