# 本机资产与基线

- PR #7 保持 OPEN。经 Git ls-remote 核实 `research/semantic-resource-02` 的 HEAD 为 `004d6899bd7948c67cc8f6e39c486ee27bef2de7`。新分支在独立工作树由该提交建立。 [预检回执](evidence/GITHUB_PREFLIGHT.json)
- 通过上一轮验证器复算 943 项引用文件的大小与 SHA-256。本机原始档和归档元数据独立复用。输入提取时再次按具体来源 pin 核对文件。 [上轮机器清单](../semantic-resource-02/DOWNLOAD_MANIFEST.json)
- 实际重编译历史 `OA:SC01:RELEASE:e9a7e950606bed48d6209bf1497ac28e6cfead775dac58b4e0107fa110b35996`，并查询旧词库索引。105,104 个原生义项、201 条 Grammar、508 个谓词 Class、77 个有 ID 的 Def 资产。旧清单按实现去重后有 73 个操作。 [原生首批回执](evidence/FIRST_BATCH.json)
- 以往 NLP-KNOWLEDGE-01 的 HowNet 原生 ID 及已用语义断言从新增集合排除。旧 COW 一整套历史义项、关系和教学材料保留各自命名空间。八个历史反向 ILI 负例继续隔离。 [断网首批回归](evidence/FIRST_OFFLINE.json)
