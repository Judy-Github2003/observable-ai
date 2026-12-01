# Observable AI · NLP-FOUNDATION-01

从正式 NLP 资源取得离线、可追溯的词义、句法、谓语论元和事件框架数据。仓库交付转换器、版本锁、许可证审计、测试和聚合回执。原始数据、完整 JSONL 和逐记录映射结果存放在本机 `build/nlp-foundation-01/`。

| 所需信息 | 文档 |
|---|---|
| 每个来源的许可证、版本、计数和获取条件 | [资源审计](RESOURCE_AUDIT.md) · [许可](DATA_LICENSES.md) |
| 表示形式和记录合同 | [理论对照](THEORY_CROSSWALK.md) · [NLP-IR](NLP_IR_SPEC.md) |
| 操作、SHA-256、确定性复跑 | [转换手册](INGESTION_PIPELINE.md) · [实施回执](IMPLEMENTATION_REPORT.md) |
| 可供下一阶段验证的候选及进入条件 | [项目映射](MAPPING_TO_OA.md) · [范围和待验证项](LIMITATIONS_AND_OPEN_QUESTIONS.md) |

转换入口使用 Python 标准库。Draft 2020-12 验证额外使用锁定的 `jsonschema` 测试依赖。下载、转换、对齐、候选映射均在研究目录执行。数据只投影到待审对象，学生训练、发布和执行状态不受研究产物影响。
