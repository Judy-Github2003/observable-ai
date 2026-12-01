# Def 生产、复用与执行

`BATCH-DEF-0001` 注册 **77 个唯一操作 ID**。排除专为位置布局服务的 4 个简短委托，计 **73 个不同可执行语义操作**，其中新增 46 个。现阶段 47 个合格操作（含复用）在新增正反例的路径上有原生返回和选中构式证据。其余继承操作受历史回归检验。操作经冻结 EM01 Manifest、Release、Invocation 编译；每次应用带 `READ_ONLY` 边界。对运行语义的改动限定到新研究 Release。

代表性的操作和正式约束如下。

| 操作 | 输入和行为 | 验证 |
|---|---|---|
| `calendar_join` | 顺序组合年、月、日并校验公历边界。返回明确的日期精度 | 完整日期、缺年度、非法闰日 |
| `relative_subject` / `relative_object` | 使用选中谓词框架把中心词绑定到关系从句的对应槽 | 角色互换、主语/宾语缺位、否定嵌入 |
| `event_adjunct` | 按类型为事件加地点、工具、同伴、受益者等信息 | 小红是受益者时保留，杯子误作受益者时拒绝 |
| `degree_comparison` | 在可比较的标度上复用同一实现，保留方向、比较标准和差值 | 类型不合与非标度性质拒绝 |
| `conditional_requirement` | 提供必要、充分和例外条件的显式范围，保持两个分支未断言 | 区分独立主体与共享主体，错用条件标记拒绝 |
| `negated_alternative` | 在纠正结构中分别表达旧命题的否定和替换命题 | 两分支语义相同时拒绝 |
| `scalar_measurement` | 规定标度和单位的类型对应，保留测量值与字符边界 | 米用于长度、克用于长度时拒绝 |

十项新增机制测试通过，包含选择后的语义值、独立变式、类型反例、主体和事件范围，以及撤销某构式后的局部行为变化。同一语义操作的布局参数写在构式条目中。定义签名、边界、来源和绑定测试逐条见 [Def 记录](evidence/BATCH-DEF-0001-RECORDS.json)；实际版本、证据和生成物哈希见 [批次清单](def_manifest.json)。

在工作树执行 `python -X utf8 -m unittest discover -s tests -p test_grammar.py -v`。非工作树复跑时，`SC01_GE03_ROOT` 指向含冻结 `chart.py` 的目录。用 `python tools/build_grammar.py --help` 取得批次复算命令参数。传入 `--ud-train` 时，使用此前核验的 `build/nlp-foundation-01/normalized-replay/UD-ZH-GSDSIMP.jsonl`。OA-AES 哈希账本和各批验收使用相同的程序。
