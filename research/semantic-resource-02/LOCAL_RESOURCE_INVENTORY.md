# 本机资源盘点

本轮先读取本机原始清单、既有 Build 和私有历史源，再使用发布渠道发现缺项和新版本。完整逐文件清单留在 `build/semantic-resource-02/private/LOCAL_FILE_HASHES.json`，SHA-256 为 `77e7948515e38793396613fbdae4dffe9a4d60630e1fca4b23ed6979fdc68ecc`。公开留存可定位的项目资产路径和摘要。 [机器摘要](evidence/LOCAL_INVENTORY_SUMMARY.json)

| 已有资产族 | 实读与校验 |
| --- | --- |
| NLP-FOUNDATION-01 原始档 | 7,922 个物理文件，全部匹配既有 SHA-256。包括 COW、OpenHowNet、英文 WordNet、PropBank、VerbNet、文档样例和旧版 UD。 |
| NLP-FOUNDATION-01 规范化 | 11 个，3,734,849,642 字节，按行实读 1,990,222 条。文件大小、SHA-256 和版本全部核对。 |
| COW 1.1 | 234,026 个规范化记录，其中 82,660 词项、105,175 义项、46,189 同义词集。保留 CILI 与 COW 原生 ID。 |
| HowNet | 243,830 个规范化记录。实读含 237,974 个义项记录和 2,540 个义原记录。发布说明中的义项数口径见机器回执。 |
| UD r2.19 | GSDSimp、Chinese-Beginner、Chinese-HK、Cantonese-HK、Chinese-CFL，27 个原始档及展开文件逐一匹配旧 pin。复用全部五个版本。 |
| SF01 / SC01 | SF01 9,752 条、SC01 98,457 条真实句 ID，其中 Tatoeba 投影 88,831 条，既有原始 TSV 实读 89,289 个非空行。冻结语料和历史教学对照都复核。旧版编译数量仅作覆盖参照。 |
| SQLite | 12 个现有索引测物理文件 SHA、表计数和大小。12 个有既有 pin 的上游构建输入独立匹配。数据库本体无旧 pin，标为当期实测。 |
| 本地字典 | 额外 3 份 SQLite 只读取文件及表级信息。权利未决，路径和哈希保存在私有审计中。 |

五个 UD 已有版本保持各自原生来源。98,457 条集合由 Tatoeba 和部分相同 UD 记录组成，切分与来源见可追溯的既有资产。 [UD 2.19 入口](https://universaldependencies.org/download.html) [项目基线 PR](https://github.com/Judy-Github2003/observable-ai/pull/6)

承接的完整 CPB/CFN 版本与文档样例单记。本地核验到样例不代表持有已许可完整发布包。对任务包具名的 CTB9、SPS、CPB3、CAMR2、CFSP、FIE、CCL、CHILDES 和对话资源同时筛查现有目录、已知命名和历史清单。缺项、原始版本未知或访问需另申请的情况保留在逐项回执。
