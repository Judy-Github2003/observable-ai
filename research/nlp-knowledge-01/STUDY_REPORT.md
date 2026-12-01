# 学习状态与断源研究实施报告

本轮实测支持有界词汇知识保持、结构化查询组合和状态撤销。D 断源得到 **172/180**，与 B/C 逐条完全一致。D 全量消融后为 **54/180**，与 A 完全一致。跨库方向出现 8 次关键错误接受，保留原始冻结结果。

## 来源、分组和准入

从 COW、HowNet 和 OMW 的已核验本机基础中选出 442 个中文词形、1,572 条来源记录和 2,806 个类型化知识候选。TRAIN/DEV/HELDOUT 来源记录分别为 1,000/287/285。OMW 用于精确 ILI 对照。共享词形和来源特定 ID 继续分开。分组、版本和私有逐条清单通过哈希绑定。

教学只提供 6 个 TRAIN ELU 与 1,758 个候选。逐项校验来源、类型和引用，调用冻结 EM01 的依赖闭包、原子发布和真实 Invocation。1,727 项激活，其中 62 项为精确 ILI。31 项共享词形候选保留 AMBIGUOUS。静默遗漏为 0。日志保留 1 次教学事务的 START/COMMITTED、6 个实际原生读回练习和逐项处置。原生快照 ID 为 `06da0bca2df4a03495f37a878a10f9583d459d84d4c490a843229d6f9efef3f7`。

## 断源

教学与 D 考试分别在新 WSL Debian chroot 中运行。Debian 包校验 SHA-256 后只解包进临时根。宿主 Windows 路径传递失败后，通过二进制 tar 传入限定文件；chroot 工具路径、非特权共享库权限和缺失的 expat/SSL 依赖在开考前逐项诊断并复验。当前独立 root 不挂载宿主文件目录，网络命名空间与宿主不同。进程 UID/GID 65534。COW、HowNet、规范化图及一个在外部确实存在的哨兵文件均返回 ENOENT，目标路由探针返回 ENETUNREACH。运行时打开范围审计、零模型调用与输入清单见 [隔离回执](evidence/EVAL_ISOLATION.json)。

D 考试加载已发布快照、题面与撤销探针。开发题面 58 个已生成，本轮冻结指标按独立持有的 180 条留出题计算。答题阶段记录 774 条真实原生方法轨迹事件。权重、L2G02、正式执行路线均在本研究运行范围外。

## 四臂比较

| 臂 | 条件 | 精确正确 | 评测时来源记录读取 | 每题中位数 μs |
|---|---|---:|---:|---:|
| A | 空知识 | 54/180 | 0 | 1.400 |
| B | 来源实时读取 | 172/180 | 1,000 | 3.900 |
| C | TRAIN 静态图 | 172/180 | 0 | 3.400 |
| D | 断源原生快照 | 172/180 | 0 | 52.840 |

B 通过冻结字节位置读取当前来源。C 是预生成的同一 TRAIN 静态图。A 实际加载空知识视图，B/C/D 共用同一查询语义。C 的准备耗时 21.106 ms，B 的准备耗时 129.109 ms。D 使用 Linux CPython 3.11.2 及原生证据调度，另外三臂使用 Windows CPython。条件与准备成本不同，耗时作为本机观察。

单项撤销将激活数量从 1,727 降至 1,720，两条依赖查询变为 UNKNOWN，独立 HowNet 查询保持。考官静态闭包检查匹配 9/9 个阶段答复。全量消融由同一原生发布机制生成空 release，恢复原 ID 后 180 条答卷逐字节一致。

## 使用命令

以下命令在研究目录执行。<PRIVATE> 为本机私有目录，<NORM> 为上一轮 normalized-replay，<NATIVE> 为锁定的 EM01 prototype 源。保持 `exam-frozen` 独立，只有评分入口读取金标。

```text
python cohort.py build --normalized <NORM> --resource-manifest ../nlp-foundation-01/resource_manifest.json --membership <PRIVATE>/membership.json --output <PRIVATE>/cohort.json
python teaching.py --cohort <PRIVATE>/cohort.json --output <PRIVATE>/lessons.json
python -m examiner generate --cohort <PRIVATE>/cohort.json --lessons <PRIVATE>/lessons.json --out <PRIVATE>/exam-frozen
python -m examiner verify --exam <PRIVATE>/exam-frozen
python tools/study.py prepare --phase teach --private <PRIVATE> --normalized <NORM> --stage <PRIVATE>/teach-stage --native-root <NATIVE>
python tools/linux_bridge.py --debs <PRIVATE>/debian --stage <PRIVATE>/teach-stage --phase teach --out <PRIVATE>/teaching --audit-log <PRIVATE>/teach.stderr
python tools/freeze_study.py --private <PRIVATE> --out <NEW_STUDY_MANIFEST>
python tools/study.py control --arm A --private <PRIVATE> --normalized <NORM> --resource-manifest ../nlp-foundation-01/resource_manifest.json --out <PRIVATE>/arm-A
python tools/study.py prepare --phase evaluate --private <PRIVATE> --normalized <NORM> --stage <PRIVATE>/eval-stage --native-root <NATIVE>
python tools/linux_bridge.py --debs <PRIVATE>/debian --stage <PRIVATE>/eval-stage --phase evaluate --out <PRIVATE>/arm-D --audit-log <PRIVATE>/eval.stderr
python -m examiner grade --gold <PRIVATE>/exam-frozen/gold.json --answers <PRIVATE>/arm-D/D.json --out <NEW_SCORE_RECEIPT>
python -m examiner grade-revocation --gold <PRIVATE>/exam-frozen/revocation_gold.json --answers <PRIVATE>/arm-D/revision_answers.json --out <NEW_REVOCATION_RECEIPT>
```

B/C 重复运行 control 并改变臂与输出目录。Windows 侧模式和测试依赖复用 Foundation 的 `jsonschema==4.25.1`。设置 `NLPK_PRIVATE` 和 `NLPK_NATIVE_ROOT` 可运行全部 19 个单元与集成测试。Debian 12、AMD64 运行包、官方地址和 SHA 见 `debian_runtime_lock.json`，`tools/isolate.sh` 启动时重新校验，从 Debian 官方下载页核验。完整私有状态、逐题答卷和失败索引存放在本机。 [Debian 官方软件包目录](https://packages.debian.org/bookworm/python3.11-minimal)
