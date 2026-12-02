# SEMANTIC-CONTENT-02

独立研究 Release 增量激活来源明确的显式语义记录。学生通过现有 SC01、GE03 Chart 和 EM01 Release／Invocation 读取和执行。SQLite 文件是经版本锁定的学生索引。原始语料和归档位于各自历史目录，构建时才读取。

- [实际生产与验收](ONE_MILLION_PRODUCTION_REPORT.md) · [正式活跃 Release](active_release_manifest.json) · [批次清单](production_manifest.json)
- [考试](BEFORE_AFTER_EVALUATION.md) · [撤销与恢复](STUDENT_INJECTION_REPORT.md) · [性能](PERFORMANCE_REPORT.md)
- [源材料复用](SOURCE_REUSE_REPORT.md) · [本机预检](CURRENT_INVENTORY.md) · [剩余缺口](LIMITATIONS_AND_NEXT_STEPS.md)

## 运行

先定位同一项目已经核验的 GE03 Chart、EM01 Memory 和 SC01 词库。学习后的私有数据库位于 `build/semantic-content-02/private/release.sqlite`，哈希见 Release 清单。在本模块目录运行。

```powershell
python -X utf8 -B -m sc02.runtime --project "C:/自研逻辑模型" --release-db "C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite" --sense "银行"
python -X utf8 -B -m sc02.runtime --project "C:/自研逻辑模型" --release-db "C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite" "用知网查“银行”的义项"
python -X utf8 -B -m sc02.verification --root "C:/自研逻辑模型" --db "C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite" --out "verification.replay.json"
```

构建入口为 `sc02.store` 和 `sc02.batch_run`。它们拒绝未知来源哈希、空合约、冲突 ID、失效依赖和未授权的权利状态。撤回项目内的研究批次只编译新的只读活动集合。每条原始记录保持它的首次批次激活来源，查询回执另标实际运行的当前编译 Release ID。按包内 Schema 下载和授权范围，私有入学生数据库由本机独立交付。公开 Git／ZIP 有复现代码及证据摘要。

复跑冻结考卷使用 `exam.py --help`，宿主在原答卷之外保存评分。Windows 宿主把冻结学生执行代码和活跃索引送入原有 WSL 隔离程序，隔离学生只能看到未评分的问题。

## 复现生产顺序

1. 在干净的隔离构建目录，使用 sc02.store 运行 sources_lexical:hownet_senses 到 SC02-LEX-0001 的 50,000 条，随后用 sc02.smoke 保存首批回执并保留 first-verified.sqlite。保留 SHA 与初测对应的代码和环境。
2. 使用 sc02.batch_run 按证据清单运行 LEXICAL 与 RELATION。词汇输入为 HowNet 和过滤后的 MiCLS 训练语境。关系输入依次为 THUOCL、HowNet 义原、历史通假字与首批有效义项的 KDML 角色。
3. 运行 batch_remaining.py 生产谓词、构式、初始句级、事件/篇章以及独立对话。运行 supplement.py 固定 CrossWOZ 对话分配，补全 RiSAWOZ 和残余 CrossWOZ 句级视图，最后补充 CLD 字形属性。
4. 用 sc02.verification、sc02.native_controls 和 exam.py 分别复跑全库完整性、原生运算和隔离冻结试卷。用 tools/recheck_delivery.py 在新解压目录核对归档清单；传 --db 可重算私有 Release 数据库 SHA 和表计数。

首批及分阶段发布的代码和数据指纹见 [生产检查点](evidence/PRODUCTION_CHECKPOINTS.json)。因同一数据库并发读锁而回滚的关系批次通过 sources:relation_tail 从已验证前缀续跑。 [恢复回执](evidence/RECOVERY_LOG.json)
