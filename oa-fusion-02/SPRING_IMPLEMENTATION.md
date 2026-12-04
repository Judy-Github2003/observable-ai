# OA-FUSION-02 Spring Boot 4.2.0 与 Spring Modulith 2.2.0 工程实现报告

## 1. 架构分层原则：纯 Kotlin 核心与 Spring 宿主严格解耦

本轮严格遵循「纯 Kotlin 内核零 Spring 依赖，Spring 只做真实工程宿主层」原则：

- **纯 Kotlin 核心模块**（`oa.fusion.contract`、`oa.fusion.kernel`、`oa.fusion.language`、`oa.fusion.runtime`）：源码与 Gradle 依赖均**不含任何 `org.springframework.*` 引用**。JDK 27 Spring Modulith 实际扫描输出证实这 4 个模块均为 **`Spring beans: none`**。
- **Spring 工程宿主模块**（`oa.fusion.observation`、`oa.fusion.providers`、`oa.fusion.spring`）：位于 `oa-fusion/spring-app`，仅依赖 `spring-boot-starter`（`4.2.0`，强制 `WebApplicationType.NONE` 非网络运行）与 `spring-modulith-api/core`（`2.2.0`），通过真实 Spring 容器完成依赖注入、模块边界强制校验、提交后事件分发与被动观测统计。

---

## 2. Spring DI 真实托管清单（A3）

源码定位：
- `oa-fusion/spring-app/src/main/kotlin/oa/fusion/providers/ProviderModuleConfiguration.kt`
- `oa-fusion/spring-app/src/main/kotlin/oa/fusion/observation/ObservationModuleConfiguration.kt`
- `oa-fusion/spring-app/src/main/kotlin/oa/fusion/spring/BootMain.kt`

实测 `java -jar oa-fusion-spring.jar inspect-beans`（JDK 28 EA，原始输出见 `evidence/eval-run/a3_spring_beans.stdout.txt`）：
- `spring_context=ACTIVE`，`web_type=NONE`，`provider_beans=9`，`network_providers=9`。
- 9 个真实 Spring 托管的 `MechanismProvider` Bean（按优先级注入 `UnifiedCapabilityNetwork(providers: List<MechanismProvider>, ...)`）：

| Spring Bean 名称 | Provider ID | 机制标识 | 优先级 | 覆盖域 | 注册方式 |
|---|---|---|---|---|---|
| `x09StatefulStrategyProvider` | `provider-x09-strategy` | `DMRV-SELECT` | 12 | `LOGIC` | `@Configuration CoreProvidersConfiguration` |
| `b0CapabilityProvider` | `provider-b0-capability` | `B0-COMBINE` | 15 | `CODE,LOGIC,MATH` | `@Configuration CoreProvidersConfiguration` |
| `dmrvStrategyProvider` | `provider-dmrv-strategy` | `DMRV-SELECT` | 20 | `LOGIC` | `@Configuration CoreProvidersConfiguration` |
| `iocDerivationProvider` | `provider-ioc-derivation` | `IOC-REG` | 20 | `MATH` | `@Configuration CoreProvidersConfiguration` |
| `pgInductionProvider` | `provider-pg-induction` | `PG-LEARN` | 20 | `CODE,MATH` | `@Configuration CoreProvidersConfiguration` |
| `semanticLanguageProvider` | `provider-semantic-language` | `GSC-CHART` | 20 | `SEMANTIC,VALIDATE` | `@Configuration CoreProvidersConfiguration` |
| `diagnosticHookProvider` | `provider-diagnostic-hook` | `FDA-X11` | 30 | `LOGIC` | `@Configuration CoreProvidersConfiguration` |
| `formalCalculationProvider` | `provider-formal-kernel` | `ES-FORMAL` | 50 | `CODE,LOGIC,MATH` | `@Configuration CoreProvidersConfiguration` |
| `genericRangeNormalizationProvider` | `provider-ext-range-normalization` | `EXT-RANGE-NORM` | 80 | `CODE,MATH` | `@ConditionalOnProperty(name=["oa.providers.extension.enabled"], matchIfMissing=true)` |

- **负控实证（A2 + A3）**：传入 `--oa.providers.extension.enabled=false` 时，Spring 容器不注册 `genericRangeNormalizationProvider`，对 `invoke range_normalize(...)` 返回 `UNRESOLVED / NO_MATCHING_CAPABILITY_PROVIDER`；启用时与纯 CLI `--with-extension-provider`（通过 `java.util.ServiceLoader` 发现）在全部 18 项批测中 **18/18 状态、值、原因完全一致**。

---

## 3. Spring Modulith 2.2.0 真实模块边界与 JDK 27 验证（A4）

源码定位：
- `oa-fusion/spring-app/src/main/java/oa/fusion/observation/package-info.java`（`@ApplicationModule(allowedDependencies = {"contract", "runtime"})`）
- `oa-fusion/spring-app/src/main/java/oa/fusion/providers/package-info.java`（`@ApplicationModule(allowedDependencies = {"contract", "kernel", "runtime"})`）
- `oa-fusion/spring-app/src/main/java/oa/fusion/spring/package-info.java`（`@ApplicationModule(allowedDependencies = {"contract", "runtime", "observation", "providers"})`）
- 内部封装包（对外隐藏，Modulith 禁止跨模块引用）：
  - `oa.fusion.kernel.internal.ProviderDigests`
  - `oa.fusion.runtime.internal.GoalSyntaxParser`
  - `oa.fusion.observation.internal.ObservationMetricsStore`
  - `oa.fusion.providers.internal.ProviderDescriptorFormatter`
  - `oa.fusion.spring.internal.ModulithReportRenderer`

JDK 27（`27.0.1.1`）实跑 `ApplicationModules.of("oa.fusion").verify()` 退出码 `0`（同时在 `:spring-app:test` 与独立进程 `java -jar oa-fusion-spring.jar verify-modules` 双重通过，原始输出见 `evidence/eval-run/a4_modulith_jdk27.stdout.txt`）：

| 逻辑模块名 | 基础包 | 直接依赖（Modulith 实测） | 传递依赖 | Spring Beans |
|---|---|---|---|---|
| `contract` | `oa.fusion.contract` | 无 | 无 | `none` |
| `language` | `oa.fusion.language` | 无 | 无 | `none` |
| `kernel` | `oa.fusion.kernel` | `contract` | `contract` | `none` |
| `runtime` | `oa.fusion.runtime` | `contract, kernel, language` | `contract, kernel, language` | `none` |
| `observation` | `oa.fusion.observation` | `contract, runtime` | `contract, kernel, language, runtime` | 6 个 Bean |
| `providers` | `oa.fusion.providers` | `contract, kernel, runtime` | `contract, kernel, language, runtime` | 4 个 Bean（含 9 个 `MechanismProvider` 实例） |
| `spring` | `oa.fusion.spring` | `contract, observation, providers, runtime` | 全部 6 个下层模块 | 3 个 Bean |

```mermaid
flowchart TD
    spring["spring (Host Shell)"] --> observation["observation (Events/Cache/Metrics)"]
    spring --> providers["providers (9 MechanismProvider Beans)"]
    spring --> runtime["runtime (UnifiedCapabilityNetwork)"]
    spring --> contract["contract (Pure Kotlin SPI)"]
    observation --> runtime
    observation --> contract
    providers --> runtime
    providers --> kernel["kernel (B0/IOC/PG/DMRV/P3)"]
    providers --> contract
    runtime --> kernel
    runtime --> language["language (GSC/SSE/SL2)"]
    runtime --> contract
    kernel --> contract
```

**无循环依赖**：所有依赖边严格自顶向下有向无环；`observation` 不依赖 `providers` 或 `kernel`，`providers` 不依赖 `observation`，`contract` 与 `language` 零出边。

---

## 4. 事务边界与提交后生命周期事件（A5）

### 4.1 为什么不伪造 Spring `@Transactional`？
`SqliteCapabilityRegistry`（`oa-fusion/kernel/src/main/kotlin/logic/capability/SqliteCapabilityRegistry.kt`）持有单条私有 SQLite JDBC 连接，并显式通过 `autoCommit = false` + `commit()` + `rollback()` 保证能力激活/撤销/恢复与 outbox 序号的原子一致性。若在外层随意挂接独立 `DataSourceTransactionManager` / `@Transactional` 代理，不仅不会覆盖该单连接事务，反而会制造「假事务一致性」风险。

因此本轮采用**真实单连接 SQLite 原子提交 + 严格提交后事件发布（Post-Commit Bridge）**：
1. `LearnedKernel`（`oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/LearnedKernel.kt#L104-L142, L306-L392`）仅在 `SqliteCapabilityRegistry` 提交成功并返回 `ACTIVE` / `REVOKED` 后，读取提交后的 `registry.lastEventSequence()`，再调用 `CapabilityLifecyclePublisher.publish(CapabilityLifecycleEvent)`。
2. 任何校验失败、不存在对象、哈希不匹配或 SQLite 回滚路径**绝不调用 `publish`**。
3. 在 Spring 宿主中，`SpringLifecycleEventBridge` 实现 `CapabilityLifecyclePublisher` 并将事件发布到 Spring `ApplicationEventPublisher`；`SpringLifecycleEventListeners` 使用真实 `@EventListener` 消费 `CapabilityLifecycleEvent`，分别驱动：
   - 消费者 1：`VersionedDiscoveryCache`（版本化发现缓存失效，推进 `minValidRevision` 并按能力失效条目）；
   - 消费者 2：`FdaLifecycleAuditLog`（记录提交序列号、能力版本、内容哈希、父钉扎与消费回执）。

### 4.2 A5 实测证据（区分发出与消费）
实跑 `lifecycle-check`（原始输出见 `evidence/eval-run/a5_spring.stdout.txt` 与 `a5_cli.stdout.txt`）：
- `ACTIVATED (v1)` → `REVOKED (v1)` → `RESTORED (v2)` 三次真实提交后：
  - `cache_invalidations = 3`，`audit_processed = 3`；
- 对不存在能力执行失败撤销 `revoke("nonexistent-cap", 99, ...)`：
  - `bad_revoke_status = REJECTED`，**`bad_revoke_false_events = 0`**；
- 两次查询触发版本化发现缓存命中：`q1 = OK:true`，`q2 = OK:true`，`cache_hits = 1`；
- 人工重放同一已提交事件（重复事件控制）：
  - Spring `published = 4`、`spring_deliveries = 4`（容器确实送达 4 次），但两类消费者均通过 `eventId` 幂等去重：**`cache_dup_ignored = 1`、`audit_dup_ignored = 1`**，`audit_processed` 保持 `3`；
- 跨进程重开同一 SQLite 文件查询：`run --state a5_spring_lifecycle.sqlite LOGIC "query lc-rule(...)"` → **`OK:true`**（v1 保持撤销，v2 持久化生效）。

---

## 5. 版本化发现缓存安全性与被动观测

- **`VersionedDiscoveryCache`**（`oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/VersionedDiscoveryCache.kt`）：缓存键强制包含 `(domain, operation, purpose, signatureDigest, stateRevision, authoritySnapshot, disabledDigest)`。只缓存发现候选元数据，**不缓存带副作用的执行结果**；任何状态修订推进、权限/禁用快照变化或提交后生命周期事件都会立即阻断陈旧命中。
- **`SpringInvocationMetricsObserver`**（`oa-fusion/spring-app/src/main/kotlin/oa/fusion/observation/ObservationModuleConfiguration.kt`）：实现 `InvocationObserver`，被动统计各机制调用次数、错误数、总耗时与峰值耗时，不反向修改调度决策（A7 验证观测开关不影响业务输出）。

---

## 6. 明确未使用的 Spring 模块及原因

| Spring 模块/能力 | 本轮状态 | 不使用原因 |
|---|---|---|
| Spring Web / WebFlux / MVC | **未启用** | 强制 `WebApplicationType.NONE`，遵守非网络运行安全约束，避免开放本地端口或引入无谓网络面 |
| Spring Data JPA / JDBC DataSource `@Transactional` | **未启用** | 避免绕过 `SqliteCapabilityRegistry` 现有单连接原子事务及 outbox 协议，拒绝「假 `@Transactional`」 |
| Spring Modulith Event Externalization / JDBC Event Publication Registry | **未启用** | 本轮离线单机研究不需要跨进程外部 Broker，且 B0 SQLite 已内置单库原子 `outbox`；本轮用真实进程内 `@EventListener` + 幂等消费回执验证事件消费链 |
| Spring Security / Actuator HTTP Endpoints | **未启用** | 无网络端点暴露，安全边界由纯 Kotlin 权限/路径别名门禁与 Research Console 门禁承担 |
| Spring AI / LLM Starter | **未启用** | Observable AI 路线禁止隐藏神经黑盒替代显式符号/组合机制 |
