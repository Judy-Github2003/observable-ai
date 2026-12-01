# NLP-FOUNDATION-01 · 实施和验收

2026-12-01。Codex 在隔离分支完成资源获取、来源审计、NLP-IR 0.2.0、实际转换和候选映射。共登记 15 个版本化来源条目。11 项有实际转换数据，合计 **1,990,222 条 NLP-IR**、3.73 GB 本机 JSONL。4 个完整基准资源条目保留 ACCESS_PENDING，分别为 CFN 1.0 和 CPB 1.0/2.0/3.0。PropBank 3.1 按实际获取的子集记录。详细数据范围与计数见 [资源审计](RESOURCE_AUDIT.md)。

## 基线和实施范围

主仓库基线是 `b9c1c820885a68ef0c29a8d9813219232841ac99`。首次 Console 预检返回 unknown task，并发现主工作树有 6 个已跟踪文件的改动与 173 项未跟踪条目。负责人明确授权登记并从已核实 HEAD 创建隔离工作树。随后控制台预检通过，操作为 `NLP-FOUNDATION-01`，活动包的补丁使用为 0/1，WORKSTATE 校验通过。借用现有受控状态接口记录 authorized action，归档 L2G01 的 REVIEW 包快照，保留现有源码与未提交内容。详见 `baseline.json`。

实施分支 `codex/nlp-foundation-01`，转换器冻结提交 `bb9108a1dd34077e1d12f9e129874c87ccfd6da6`。程序、模式、资源清单、测试、说明及结果全部位于新的研究目录。正式执行线路与既有实验留在原有快照。最终重核 25 个 CMP01、EL01、L2G01 和项目记忆的引用文件、2 个历史 ZIP 的 SHA-256，以及这些 worktree 的提交与受跟踪状态。研究任务未运行 L2G02、MiniCPM 或学生训练，本次接入属于离线证据层。

## 取得与转换

| 来源 ID | 转换状态 | 实际 IR 条数 | 转换时的 schema 抽样数 | 诊断事件 | 输出文件 |
|---|---|---:|---:|---:|---|
| COW-1.1 | CONVERTED | 234,026 | 1,174 | 0 | COW-1.1.jsonl |
| OMW-EN-2.0 | CONVERTED | 481,257 | 2,410 | 0 | OMW-EN-2.0.jsonl |
| HOWNET-OPEN | CONVERTED | 243,830 | 1,222 | 0 | HOWNET-OPEN.jsonl |
| PWN-3.0 | CONVERTED | 485,892 | 2,435 | 0 | PWN-3.0.jsonl |
| PWN-3.1 | CONVERTED | 486,453 | 2,437 | 0 | PWN-3.1.jsonl |
| PROPBANK-3.4 | CONVERTED | 34,645 | 7,566 | 734 | PROPBANK-3.4.jsonl |
| PROPBANK-3.1-ANN | CONVERTED | 18,510 | 96 | 1 | PROPBANK-3.1-ANN.jsonl |
| VERBNET-3.4 | CONVERTED | 609 | 329 | 0 | VERBNET-3.4.jsonl |
| CPB-1.0 | ACCESS_PENDING | — | — | — | — |
| CPB-2.0 | ACCESS_PENDING | — | — | — | — |
| CPB-3.0 | ACCESS_PENDING | — | — | — | — |
| CPB-1.0-PREVIEW | CONVERTED | 1 | 1 | 0 | CPB-1.0-PREVIEW.jsonl |
| UD-ZH-GSDSIMP | CONVERTED | 4,997 | 26 | 0 | UD-ZH-GSDSIMP.jsonl |
| CFN-1.0 | ACCESS_PENDING | — | — | — | — |
| CFN-1.0-DOC-SAMPLES | CONVERTED | 2 | 2 | 0 | CFN-1.0-DOC-SAMPLES.jsonl |

每条转换记录均验证了局部引用、文本哈希、字符跨度、版本化来源身份和许可。以上表仅列转换过程中的结构抽样。之后独立流式执行 Draft 2020-12，精确完成 **1,990,222 条**全量结构校验。解包冻结源码后全量复跑，11 个输出 SHA-256 一致。第一次全量收据的 schema 哈希字段因 Windows 工作副本使用了 CRLF 而有差异。结构定义相同，正文和数据回执中的逐源结果逐字节一致。修复工作副本行尾后，UD、CFN 文档样例和 CPB 预览两侧三源复跑的完整回执逐字节一致。交付以冻结 Git 源的 LF schema 全量回执为准。交付的 `conversion_manifest.json` SHA-256 为 `e764b8a9498cde7b2ff47a2319f170ddc3b3f17cd28f96f3803a9799283c1666`。

## 映射证据

从真实中文词汇记录抽取 17 个借贷相关义项 Class 候选。COW 和 HowNet 的多义项继续保留自己的来源身份。真实 UD 句记录产生 24 条句法观察；CFN 官方示例提供 1 个场景 Class 候选和 6 个限定于场景的角色 Class 候选。英语真实 `lend.01` roleset 的 `ARG0 / ARG1 / ARG2` 与 `give-13.1` 实际声明的 Agent、Theme、Recipient 生成 3 条上下文限定候选。改变 roleset 的负对照均停为 UNKNOWN。原生 VerbNet 的成员分组与原生 PropBank roleset 分开保存。

程序形成一个 ELU 备审草案和现有 Def 的复用审查引用。树指针缺少场景和实体时，GoalCandidate 为 UNKNOWN；把声明当请求的合成负控为 REJECTED。已创建原生 Goal 数为 0、激活 Def 数为 0。结果反映证据分层与候选预览。能力学习和自然语言泛化需要另行测量。

## 核验命令与结果

以下命令于研究目录执行。<BUILD> 是本轮本机输出根，<COMMIT> 是上述冻结提交。Windows 验证依赖安装到独立的 `validation-deps`，测试时通过会话内的 PYTHONPATH 引入。主转换器使用 Python 标准库。

```text
python assemble_manifest.py
python -m unittest discover -s tests -v
python -m adapters.lexical --raw <BUILD>/raw
python fetch.py --raw <BUILD>/raw
python audit_offline.py <BUILD>/operations/PRIMARY_OFFLINE.json convert.py --raw <BUILD>/raw --out <BUILD>/normalized --converter-commit <COMMIT> --schema-check
python audit_offline.py <BUILD>/operations/REPLAY_OFFLINE.json convert.py --raw <BUILD>/raw --out <BUILD>/normalized-replay --converter-commit <COMMIT> --schema-check
python validate_normalized.py --engine rust --receipt <BUILD>/operations/EXACT_SCHEMA_GROUP.json <BUILD>/normalized/SOURCE.jsonl
python audit_offline.py <BUILD>/operations/MAPPING_OFFLINE.json mapping_probe.py --normalized <BUILD>/normalized --report <BUILD>/operations/MAPPING_RECEIPT.json --private-details <BUILD>/operations/MAPPING_LOCAL_ONLY.json
```

- 资源清单 Schema 通过，共 15 项。测试在设置 NLP_FOUNDATION_RAW 后运行，27 项全通过，含真实 COW/OMW 图、各适配器和 Unicode/版本/权限负控。
- UD 官方验证器以 language zh、level 5 校验全三分片，通过并保留 3,106 条上游警告。包含源文本片段的原验证日志留在本机，摘要和命令见 `docs/SYNTAX_FRAMES.md`。
- 词网和义原资源的图校核复跑一致。两套 Draft 2020-12 验证器在 COW、UD、CFN 输出上的全量计数与文件哈希一致。全库校验用 `jsonschema-rs==0.63.2`；本机核验的官方 Windows wheel SHA-256 为 `59e0ebc1b0dd91f3094e959a563be8d387ca43333f9d7607784652b4ebd1cd6a`。
- 转换与映射均使用 Python 进程审计钩子，三个正式运行的 net socket 和子进程启动事件为 0。下载与官方验证使用独立流程。
- 输入任务包 ZIP 的 CRC 和 20/20 清单哈希通过。输入包 SHA-256 见 `baseline.json`。最终结果只归档本研究目录及单独的交付身份文件；SHA-256、CRC 与成员校验另附出包回执。

## 保留的缺陷和障碍

- CPB 与 CFN 的完整发布缺少官方访问；只转换可依法获得的公开预览或说明示例。OpenHowNet 的 API 档案经过完整本机转换；源数据独立再分发条款保持 UNKNOWN，正式申请版另记。
- PropBank 3.1 整包官方传输关闭后保留 5 个成功获取的文件。源文件中一条不符合数值定位的记录以 ERROR 保留，缺少对应正文的树指针保留原坐标和明确的跨度缺口。PropBank 3.4 的角色示例未对齐问题仍保留，参见谓语资源审计。
- COW/OMW 的 ILI 对照中 2,033 个 COW synsets 没有唯一对应。WordNet 版本、英语映射和汉语角色的联系应分别审定。
- 早期集成独立复核发现候选 ID 冲突、来源对照过宽与并发发布窗口。冻结版本将实体/角色/范围纳入候选身份，严格绑定来源版本、文件与许可，并使用锁加整目录发布。相关负控已纳入测试。
