# OA-FUSION-02 起步说明（START_REPORT）

- **任务编号**：`OA-FUSION-02`
- **研发执行者**：Gemini 4 Neon（主力研发工程师，2026-12-04）
- **继承基线**：GitHub PR #27（`codex/oa-meta-learning-01`，交付提交 `a1c80d430807ab230d542b5c910547d49d31c8f3`，冻结源码提交 `96f6ce0d5e1d41b5e2ffffd9c63e260698f55f7c`）
- **独立分支与封存候选**：分支 `gemini/oa-fusion-02`，封存源码提交 **`2074842a60b47b259ddc1dc0ce74bb74aee4d989`**
- **双 JAR 封存制品**：
  - 纯 CLI：`artifacts/oa-fusion-runtime.jar`（16,443,277 B，SHA-256 `2bdb8f93b0ac1b19ff7497ddacb79dd32dd4d78917e71020ea40d5179d098319`）
  - Spring Modulith 宿主：`artifacts/oa-fusion-spring.jar`（34,473,800 B，SHA-256 `a733dea62fe8ebcf702f9b93c42b046bacbd7bc17d4bc7000da935350a1c635e`）
- **工具链**：Gradle `9.9.3`（全离线复用本地双缓存）、编译与 Spring Modulith 验证 `JDK 27 (27.0.1.1)`、双 JAR 独立运行 `JDK 28 EA`、Kotlin `2.5.0`、Spring Boot `4.2.0`、Spring Modulith `2.2.0`、SQLite JDBC `3.54.1.0`。

---

## 一、做了什么

1. **P1 统一能力网络（纯 Kotlin 零 Spring 依赖）**：在 `oa.fusion.contract` 中定义了统一契约（`MechanismProvider`、`AcquiredCapability`、`CapabilityGoal`、`CapabilityInvocation`、`SemanticSlot/SemanticContract` 及生命周期事件接口）；在 `oa.fusion.runtime` 中实现共享调度器 `UnifiedCapabilityNetwork`（发现 → 契约绑定 → 执行 → FDA 追踪）。将 B0/V2/X10/SD/E3、IOC、PG、DMRV/X09、GSC/SSE/SL2/L2G（含 `L2G-BRIDGE -> context.dispatch(math_binary) -> ES-FORMAL` 真实跨机制消费）、X11 诊断接入统一网络；新增独立非考试扩展提供者 `GenericRangeNormalizationProvider`（`EXT-RANGE-NORM`），仅在宿主配置或 `ServiceLoader` 中登记，不修改中央路由器。
2. **P2 深化 Spring Boot 4.2.0 + Spring Modulith 2.2.0 工程层**：在 `spring-app` 中保持 `WebApplicationType.NONE` 非网络运行，以真实 Spring DI 注册 9 个 `MechanismProvider` Bean（8 核心 + 1 `@ConditionalOnProperty` 扩展）；在 JDK 27 上通过真实 `ApplicationModules.of("oa.fusion").verify()` 校验 7 个无环模块（`contract/kernel/language/runtime/observation/providers/spring`）及 `.internal` 封装；在 SQLite 单连接原子提交成功后发布真实 Spring `ApplicationEventPublisher` 提交后事件（`ACTIVATED/REVOKED/RESTORED`），由 `@EventListener` 消费者驱动 `VersionedDiscoveryCache` 失效与 `FdaLifecycleAuditLog` 审计（含回滚/失败 0 误发、重复事件幂等忽略、跨进程重开验证）。
3. **P3 递归二级能力组合（研究目标）**：突破 X10 单层扁平组合，允许已持久化且活跃的组合能力 `C=A+B` 作为一等父能力参与二级组合 `E=C+D`；新增语义角色/单位/作用域槽位契约过滤同型异义干扰项，并对同语义竞争候选保守拒绝（`COMPETING_TYPED_COMPOSITIONS`）；完整跑通热工报警链与异构配额链两套独立链路、真实两级父消费 FDA 追踪（`depth=2` + `depth=1`）、祖先 `A v1` 撤销传递阻断 `C v1` 与 `E v1`、恢复 `A v2` 不静默升级、以及显式重绑 `C v2`/`E v2` 跨进程复现。

## 二、没有做什么（边界声明）

- 未触动任何冻结历史分支与资产（`main`、PR #27、01R、`lexical.sqlite`、`release.sqlite` 前后 SHA-256 100% 一致）；未将受限数据库复制到结果包或 Git 分支。
- 未引入网络 Web 服务、JPA/Hibernate、外部消息队列或伪造的 Spring `@Transactional` 代理；未改变核心推理/学习算法为神经网络；未声称涌现、通用智能、语义泛化或自主演化。
- P3 递归组合目前限定为受控二级二元流水线（`maxRecursionLevel = 2`），尚未扩展为任意深度/多分支 DAG 规划器。

## 三、验收结果总览（A1–A8 全通过）

| 验收项 | 结果 | 关键实测证据 |
|---|---|---|
| **A1** 共同能力网络 | **PASS** | 18/18 跨领域独立 oracle 全通过；观测到 48 个 distinct mechanism key；`L2G-BRIDGE -> ES-FORMAL` 跨机制事件 91 条 |
| **A2** 扩展性 | **PASS** | 静态核查中央路由器/运行时零硬编码 `range_normalize`；CLI 无 `--with-extension-provider` 与 Spring `--oa.providers.extension.enabled=false` 均 `UNRESOLVED`，启用后 `P05/P06/P07/P08/P15` 全通过并产出 `EXT-RANGE-NORM` 轨迹 |
| **A3** Spring DI | **PASS** | 真实注册 9 个 `MechanismProvider` Bean；18/18 CLI vs Spring 状态/值/原因完全一致（计算耗时 237.7ms vs 244.1ms；总耗时 447.8ms vs 1815.9ms，诚实区分框架启动成本） |
| **A4** Modulith | **PASS** | JDK `27.0.1.1` 执行 `verify-modules` 退出码 0；7 个真实模块无环验证通过，纯 Kotlin 核心 4 模块 `Spring beans: none` |
| **A5** 生命周期事件 | **PASS** | 3 次提交 → 3 次缓存失效 + 3 次审计处理；失败撤销 0 误发；重复重放幂等忽略 1 次；Spring `@EventListener` 实收 4 次（含 1 次重复测试）；重开 SQLite 查询 `OK:true` |
| **A6** 冻结功能回归 | **PASS** | 4 域基线对照 CLI/Spring 100% 一致；`VALIDATE` 正例 D `OK:valid`、篡改例 D2 `REJECTED:SCOPE_CONFLICT`，均 `search_attempts=0`；6 份冻结资产前后 SHA-256 全一致 |
| **A7** FDA 观测等价 | **PASS** | CLI 与 Spring 观测开/关均 18/18 输出等价；批量追踪事件数均为 1845 条 |
| **A8** 递归能力组合 | **PASS** | 热工链 `C` 6/6、`E` 8/8、两级父追踪 8/8、撤销阻断/不静默升级/重绑重开 8/8（钉扎 `2,1,2,1`）；配额异构链 `E` 6/6；竞争候选保守拒收 `COMPETING_TYPED_COMPOSITIONS` |

> **诚实披露**：进程外评估首轮（Run 1）因评估脚本 `P12` 对冻结 `HistoricalEbp.kt` 中 `RETRIEVAL` 返回值笔误导致 `A1` 报告 17/18，首轮失败原件保留于 `evidence/EVALUATION_SUMMARY_RUN1_ORACLE_TYPO.json`；在不改动封存候选源码与双 JAR 任何字节的前提下修正评估器笔误后，Run 2 达到 8/8 全通过。此外，评估采用同机进程外隔离，尚无 OS 容器级强隔离。

## 四、证据入口

- 62 项历史机制总账：`FUSION_LEDGER.tsv`
- Spring 工程实现与模块图：`SPRING_IMPLEMENTATION.md`
- 递归组合实验报告：`COMPOSITION_REPORT.md`
- 完整评测与资源/隔离披露：`EVALUATION_REPORT.md`
- 机器可读原始证据：`evidence/CANDIDATE_SEAL.json`、`evidence/JUNIT_TEST_RECEIPT.json`、`evidence/EVALUATION_SUMMARY.json`、`evidence/FROZEN_BASELINE_{BEFORE,AFTER}.json`、`evidence/MCP_CALLS.jsonl`、`evidence/eval-run/`

## 五、剩余问题与下一步建议

1. 递归组合目前限定 `maxRecursionLevel = 2` 且为二元串联流水线，后续可研究有界多分支 DAG 组合与跨机制（如 IOC/PG/Language 产出能力）持久化复用。
2. 语义槽位合同当前由调用方/教学方显式标注，尚未与中文自然语言前端（GSC/SSE）自动联合推导。
3. 进程外评估目前运行于同宿主机；若需更强盲评隔离，可在后续轮次引入只读容器或独立评测账户。
