# Observable AI 中文显式语义基础设施 SF01

SF01 在隔离研究分支上连接三条可复验路径。外部资源转换为保留原生标签、篇章边界和权利的 OA-Treebank。离线候选经过 OA-AES 记账后，其中经项目审查的可执行合同由 EM01 ELU 发布。学生在有界 GE03 chart 中用 Class、Grammar 和 Def 从输入计算语义 IR、对话结果和只读 Goal 候选。

- [能力盘点](CAPABILITY_AUDIT.md) 与 [覆盖图](SEMANTIC_COVERAGE_MAP.md) 框定本轮能力和历史回归边界。
- [资源审计](RESOURCE_AUDIT.md)、[数据权利](THIRD_PARTY_DATA.md)、[理论对照](THEORY_CROSSWALK.md) 记录资源版本、许可、视图与转换。
- [学生注入](STUDENT_INJECTION_REPORT.md) 和 [测试报告](EVALUATION_REPORT.md) 给出实际执行证据与评分口径。
- [限制与后续顺序](LIMITATIONS_AND_NEXT_STEPS.md) 列出仍未达到的目标。
- 实验聚合在 `evidence/EVALUATION_RESULTS.json`，结果 ZIP 的根层有最终 `SYNC_RECEIPT.md` 和 `DELIVERY.json`。

## 本地使用

在 `research/semantic-foundation-01` 中运行以下代码。需要实际冻结的 GE03 `student/chart.py` 与 EM01 `prototype/memory.py`。加载函数核验内容哈希。

```python
from pathlib import Path
from sfo.runtime import Session

student = Session(
    native_root=Path(r"C:/自研逻辑模型/build/grammar-engine-03/worktree/experiments/grammar-engine-03/student"),
    em01_root=Path(r"C:/自研逻辑模型/build/executable-memory-01/worktree/experiments/executable-memory-01/prototype"),
)
result = student.analyze("小王把苹果给了小李。")
print(result["answer"])
print(result["semantic_ir"])
print(result["trace"]["grammar_ids_used"])
```

用 `python -X utf8 -m unittest discover -s tests -v` 跑当前模块的单元和复核用例。原生运行测试使用 `SF01_GE03_ROOT` 与 `SF01_EM01_ROOT` 显式指向上面的冻结目录。真实五臂复跑由 `tools/evaluate.py --help` 列出路径参数，附带教前数据的 pin、旧 L2G01 Git pin 和 Debian 包核验。评测只写到指定新目录。需要先用 `tools/source_projection.py` 生成本地 COW 投影，如用已有经核验投影可直接重放。GSDSimp 断网探针仅读官方 TEST 的私有材料，原文留在本机。

其中 Debian SQLite 动态库仅供旧臂历史模块导入。监督程序在一次性根目录中解包，不安装系统包。[Debian 官方构件与 SHA-256](https://packages.debian.org/bookworm/amd64/libsqlite3-0/download)

## 证据和发布边界

- `grammar_manifest.json` 的结构候选、`grammar_curated.json` 的项目审查条目以及测试中的实际执行证明分别计数。
- 归档包含程序、配置、哈希、合成复核样例与聚合凭据。具限制、权利不明确或选择本地留存的原文、完整 JSONL、真实题面的输出和私有义项投影均位于本机。
- 项目独立输出的合同属于教师研发成果。真实语料按各自原始视图作证，语料数量、规则数量和广泛语义能力各自报告。

