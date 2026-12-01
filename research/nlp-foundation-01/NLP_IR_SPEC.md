# NLP-IR 0.2.0

随包 0.1.0 的句级合同扩展为单一记录封装。0.2.0 增加 `record_kind`、`source_native`、`knowledge`、`diagnostics`。词典记录、框架定义和依赖外部树库的 stand-off 注释允许 `document.text` 与 `text_sha256` 同时为 null。真实原文可用时，保留解码后的完整 Unicode 序列和 SHA-256。原始文件哈希和格式提供独立字节证据。

- 全局 ID 由 source ID、版本、记录种类和原生记录 ID 组成。特殊字符经过百分号转义。出处保留原生记录 ID、路径、文件 SHA、适配器和定位信息。重复全局 ID 会停止该次转换。
- 句级层分别保存 tokens、dependencies、mentions、predicates、arguments、frames、operators、goal_candidates 和 evidence。每条角色保留来源模式和原生角色 ID；多个义项、框架与角色竞争可以共存。
- 词典和清单记录使用 `knowledge` 保存结构化语义字段，附完整 `source_native`。原生 XML 元素属性和子结构、CoNLL-U 注释和十列等由对应适配器保存。空结构仍由版本及种类解释。
- 原始输入跨度记录在来源字段。标准跨度使用零起点、右开区间和 Unicode code point；字节或 UTF-16 边界转换须命中完整字符。缺少原文或无法验证时使用 null 加诊断或原生指针。本轮无需 NFC/NFKC，保留原始文字和表面形。
- 文档状态为 RESOLVED、UNKNOWN、AMBIGUOUS、REJECTED 或 ERROR。句法树转换成功仍可保留语义 UNKNOWN。已标注义项或关系只代表上游的观测、声明或编辑结果。
- `GoalCandidate` 要求 `executable=false`，角色、scope、authority_requirements 和 evidence_ids 单独记录；无法判定的候选可以返回 UNKNOWN、AMBIGUOUS 或 REJECTED。
- 每条 IR 都有来源和许可证链。语料正文许可与标注许可从资源清单分别查。源依赖图、分片计数和整库 SHA 见转换回执。

JSON Schema 负责结构合同，`validate_semantics` 在转换时逐条检查文档哈希、跨度、局部引用、角色归属和许可证对应。跨资源引用由各来源的图审计单独实现。对已发布版的兼容性变更通过新版本和迁移说明记录。
