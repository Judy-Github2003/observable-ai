# OA-FUSION-02 综合验收与独立评估报告（EVALUATION_REPORT）

## 1. 封存候选与评测纪律

- **封存分支与源码提交**：`gemini/oa-fusion-02` @ **`2074842a60b47b259ddc1dc0ce74bb74aee4d989`**（基线 `a1c80d430807ab230d542b5c910547d49d31c8f3`）
- **封存时间**：`2026-12-04T08:49:29Z`（早于全部进程外正式评估运行）
- **封存制品 SHA-256**：
  - `artifacts/oa-fusion-runtime.jar`：`2bdb8f93b0ac1b19ff7497ddacb79dd32dd4d78917e71020ea40d5179d098319`（16,443,277 B）
  - `artifacts/oa-fusion-spring.jar`：`a733dea62fe8ebcf702f9b93c42b046bacbd7bc17d4bc7000da935350a1c635e`（34,473,800 B）
- **内部单元与集成测试回执**（`evidence/JUNIT_TEST_RECEIPT.json`，JDK 27 离线 Gradle 9.9.3）：
  - `:kernel:test` 20/20、`:language:test` 12/12、`:runtime:test` 3/3、`:spring-app:test` 2/2 → **合计 37/37 PASS（0 失败、0 错误、0 跳过）**。
- **隔离边界诚实披露**：独立 Python 评估器（`evaluators/run_oa_fusion_02_eval.py`）零导入学生源码，以独立外部子进程方式调用封存的双 JAR 并用独立 Python oracle 判分；但运行于同一宿主机与文件系统（**不具备 OS 容器级或独立系统账户级强隔离**），特此明示。
- **原始失败记录保留**：首轮进程外评估（Run 1，`2026-12-04T08:51:26Z`）出现 `A1` 17/18（`P12 diagnose RETRIEVAL` 预期字符串在评估脚本中误写为 `TEACH_CANDIDATE_OR_CONTRACT:USE_OBSERVATION`，而冻结源码 `HistoricalEbp.kt#L30-L32` 的规范输出是 `DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE:OBSERVE_STAGE`）。原始 Run 1 结果完整保留于 `evidence/EVALUATION_SUMMARY_RUN1_ORACLE_TYPO.json`；在不修改封存候选源码与双 JAR 任何字节的前提下修正评估脚本 `P12` 预期后，Run 2（`2026-12-04T08:55:07Z`）全部通过。

---

## 2. A1–A8 逐项实测结果

| 编号 | 验收项 | 判定 | 核心实测指标 | 原始证据文件 |
|---|---|---|---|---|
| **A1** | 共同能力网络 | **PASS** | 18/18 独立 oracle 通过；覆盖 MATH/LOGIC/CODE/SEMANTIC/EXT 48 个 distinct mechanism key；`L2G-BRIDGE -> ES-FORMAL` 跨机制事件 91 条 | `evidence/eval-run/parity_{cli,spring}_{out,trace}.tsv` |
| **A2** | 扩展性 | **PASS** | `UnifiedCapabilityNetwork.kt` 与 `UnifiedRuntime.kt` 零硬编码 `range_normalize` / `GenericRangeNormalizationProvider`；CLI 无扩展标志与 Spring `--oa.providers.extension.enabled=false` 均返回 `UNRESOLVED/NO_MATCHING_CAPABILITY_PROVIDER`；启用后 `P05=75`, `P06=100`, `P07=REJECTED(INCONSISTENT_INPUT_UNITS)`, `P08=REJECTED(INVALID_RANGE_BOUNDS)`, `P15=25`，P05 产生 3 条 `EXT-RANGE-NORM` FDA 事件 | `evidence/EVALUATION_SUMMARY.json` |
| **A3** | Spring DI | **PASS** | 9 个真实 Spring 托管 `MechanismProvider` Bean；18/18 CLI vs Spring 状态/值/原因 100% 一致 | `evidence/eval-run/a3_spring_beans.stdout.txt` |
| **A4** | Spring Modulith | **PASS** | JDK `27.0.1.1` 执行 `verify-modules` 退出码 0；耗时 `4431.24 ms`；7 个模块无环验证通过 | `evidence/eval-run/a4_modulith_jdk27.stdout.txt` |
| **A5** | 提交后生命周期事件 | **PASS** | CLI/Spring 双宿主均实现：3 次提交 → `cache_invalidations=3`, `audit_processed=3`, `bad_revoke_false_events=0`, `cache_hits=1`, 重复重放 `cache_dup_ignored=1`, `audit_dup_ignored=1`; Spring `@EventListener` `spring_deliveries=4`; 重开 SQLite 查询 `OK:true` | `evidence/eval-run/a5_{cli,spring}.stdout.txt` |
| **A6** | 冻结功能回归 | **PASS** | 4 域基线对照 CLI/Spring 4/4 一致；`VALIDATE` D 正例 `OK:valid`（`search_attempts=0`）、D2 篡改例 `REJECTED:SCOPE_CONFLICT`（`search_attempts=0`） | `evidence/eval-run/a6_{d_valid,d2_tamper}_trace.tsv` |
| **A7** | FDA 观测等价 | **PASS** | CLI 观测开 vs 关 **18/18 一致**（1845 条事件）；Spring 观测开 vs 关 **18/18 一致**（1845 条事件） | `evidence/eval-run/parity_{cli,spring}_notrace_out.tsv` |
| **A8** | 递归能力组合 | **PASS** | 热工链 `C` 6/6、`E` 8/8、两级父追踪 8/8、撤销阻断/不静默升级/重绑 CLI 重开 8/8（钉扎 `2,1,2,1`）；配额异构链 `E` 6/6；竞争候选保守拒收 `COMPETING_TYPED_COMPOSITIONS` | `evidence/eval-run/a8_recursive/` |

---

## 3. CLI 与 Spring 同合同对照及耗时拆解（区分启动与计算）

在相同输入 `parity_input.tsv`（18 题，含 4 域、IOC、PG、DMRV、X11、多步中文转移、意愿未决与 5 条扩展提供者正负例）及相同资源门下：

| 指标 | 纯 Kotlin CLI JAR（JDK 28 EA） | Spring Modulith JAR（JDK 28 EA） | 差异分析 |
|---|---:|---:|---|
| 18 题独立 oracle 通过 | **18 / 18** | **18 / 18** | 完全一致 |
| CLI vs Spring 逐题合同一致 | **18 / 18** | **18 / 18** | 状态、值、原因 100% 一致 |
| FDA 追踪事件总数 | **1845** | **1845** | 事件数完全一致 |
| 18 题纯业务计算耗时总和（`elapsed_ns` 之和） | **237.652 ms** | **244.127 ms** | 同一执行内核，计算耗时量级一致（差 +6.48 ms） |
| 进程端到端 Wall-Clock 耗时 | **447.76 ms** | **1815.86 ms** | Spring 容器启动与 Bean 装配带来约 **+1.37 s** 启动开销 |

**结论**：启用 Spring Boot 4.2.0 带来清晰的 DI、模块边界校验与事件消费者工程收益，但**并不带来计算加速**，且会引入约 1.37 秒的容器启动成本；纯 Kotlin CLI 仍是轻量化执行基线。

---

## 4. 逐题对照明细（P01–P18）

| ID | 域 | 预期 | CLI 结果 | Spring 结果 | 一致性 | 机制路径摘要 |
|---|---|---|---|---|---|---|
| P01 | MATH | `OK / 9007199254740991` | `OK / 9007199254740991` | `OK / 9007199254740991` | PASS | `FormalCalculationProvider -> ES-FORMAL/EXACT-ARITH` |
| P02 | MATH | `OK / 246913578` | `OK / 246913578` | `OK / 246913578` | PASS | `FormalCalculationProvider -> ES-FORMAL/EXACT-ARITH` |
| P03 | MATH | `OK / 5 kg/m3` | `OK / 5 kg/m3` | `OK / 5 kg/m3` | PASS | `IocDerivationProvider -> IOC-FACT-PORT -> IOC-REG` |
| P04 | MATH | `OK / 11` | `OK / 11` | `OK / 11` | PASS | `PgInductionProvider -> PG-LEARN -> PG-EXECUTE` |
| P05 | MATH | `OK / 75` | `OK / 75` | `OK / 75` | PASS | `GenericRangeNormalizationProvider -> EXT-RANGE-NORM` |
| P06 | MATH | `OK / 100` | `OK / 100` | `OK / 100` | PASS | `EXT-RANGE-NORM`（上界截断） |
| P07 | MATH | `REJECTED` | `REJECTED / INCONSISTENT_INPUT_UNITS` | `REJECTED / INCONSISTENT_INPUT_UNITS` | PASS | `EXT-RANGE-NORM`（单位不一致拒收） |
| P08 | MATH | `REJECTED` | `REJECTED / INVALID_RANGE_BOUNDS` | `REJECTED / INVALID_RANGE_BOUNDS` | PASS | `EXT-RANGE-NORM`（区间退化拒收） |
| P09 | LOGIC | `OK / true` | `OK / true` | `OK / true` | PASS | `FormalCalculationProvider -> B0-IR/B0-INTERPRET` |
| P10 | LOGIC | `OK / true` | `OK / true` | `OK / true` | PASS | `FormalCalculationProvider -> B0-IR/B0-INTERPRET` |
| P11 | LOGIC | `OK / true` | `OK / true` | `OK / true` | PASS | `DmrvStrategyProvider -> DMRV-SELECT` |
| P12 | LOGIC | `OK / DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE:OBSERVE_STAGE` | 同左 | 同左 | PASS | `DiagnosticHookProvider -> KVA-EBP/FDA-X11` |
| P13 | CODE | `OK / 3` | `OK / 3` | `OK / 3` | PASS | `FormalCalculationProvider -> FORMAL-CODE` |
| P14 | CODE | `OK / 12` | `OK / 12` | `OK / 12` | PASS | `PgInductionProvider -> PG-LEARN -> PG-EXECUTE` |
| P15 | CODE | `OK / 25` | `OK / 25` | `OK / 25` | PASS | `EXT-RANGE-NORM`（跨 CODE 域复用） |
| P16 | SEMANTIC | `OK / 3` | `OK / 3` | `OK / 3` | PASS | `SemanticLanguageProvider -> L2G-BRIDGE -> ES-FORMAL` |
| P17 | SEMANTIC | `OK / 5` | `OK / 5` | `OK / 5` | PASS | 多步转移 `SL2-STATE -> L2G-BRIDGE -> ES-FORMAL` |
| P18 | SEMANTIC | `UNRESOLVED` | `UNRESOLVED / INCOMPLETE_OR_AMBIGUOUS_EVENT_CHAIN` | 同左 | PASS | 意愿句 `想` 保守拒决（零幻觉） |

---

## 5. 冻结资产前后哈希核验（A6）

完整机器可读证据见 `evidence/FROZEN_BASELINE_BEFORE.json` 与 `evidence/FROZEN_BASELINE_AFTER.json`（`all_frozen_assets_identical = true`）：

| 冻结资产 | 字节数 | 研发前 SHA-256（前 16 位） | 研发后 SHA-256（前 16 位） | 状态 |
|---|---:|---|---|---|
| `build/oa-meta-learning-01/OA_META_LEARNING_01_RESULT_2026-12-04.zip` | 48,439,466 | `49895e9a66587a44` | `49895e9a66587a44` | **IDENTICAL** |
| `build/sse02/private/lexical.sqlite` | 282,914,816 | `0d3505898d9c23d7` | `0d3505898d9c23d7` | **IDENTICAL** |
| `build/semantic-content-02/private/release.sqlite` | 5,349,056,512 | `42904e1a6b079d16` | `42904e1a6b079d16` | **IDENTICAL** |
| `build/oa-fusion-01r/contract-api.zip` | 13,262 | `507e055d2dff4c7d` | `507e055d2dff4c7d` | **IDENTICAL** |
| `build/oa-fusion-01r/OA_FUSION_01R_CONTRACT_c46020c7.zip` | 13,466 | `54e813861bbd4ffb` | `54e813861bbd4ffb` | **IDENTICAL** |
| `build/oa-fusion-01r/OA_FUSION_01R_RESULT_2026-12-04.zip` | 355,047,770 | `54cd73eb8f67de94` | `54cd73eb8f67de94` | **IDENTICAL** |
| Git 分支 `main` / PR #27 / 01R commits | — | `c5f36c45` / `a1c80d43` / `4728f7fe` | 完全一致 | **IDENTICAL** |

## 6. IDEA MCP 工程操作合规记录

所有构建、封存提交、只读模块检查与进程外评估均通过本机 IntelliJ IDEA MCP Server（`http://127.0.0.1:64342/stream`，协议 `2025-03-26`，`2026.3.1`）发起并自动记录至 `evidence/MCP_CALLS.jsonl`（同时包含 `NATIVE_MCP` 与 `MCP_TERMINAL` 调用记录，所有敏感字段自动脱敏）。
