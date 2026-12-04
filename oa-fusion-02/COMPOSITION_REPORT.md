# OA-FUSION-02 递归能力组合实验报告（COMPOSITION_REPORT）

## 1. 从 PR #27 X10 基线到 P3 递归二级组合

PR #27 的 X10 能力组合已验证单层扁平组合（`C = A + B`，仅允许 `origin == x10_typed_teaching` 的基础教学叶能力作为父能力，且仅凭程序类型 `Int64/String/Bool3` 匹配）。其核心局限有三点：
1. 持久化后的组合能力 `C` 无法作为一等父能力继续组合为更深一层能力 `E = C + D`；
2. 仅靠程序类型匹配无法区分「同程序类型、不同语义角色/单位/作用域」的干扰能力（例如 `Int64[celsius]` 与 `Int64[kpa]`）；
3. 尚未验证两级传递依赖下祖先 `A v1` 撤销是否阻断两层后代（`C v1` 与 `E v1`）且在恢复 `A v2` 后不静默升级。

本轮 P3 在不引入任何目标专用编排脚本、不喂给学生金标输出的前提下，对 `CapabilityComposer.kt`、`MetaComposition.kt`、`LearnedKernel.kt` 和 `MetaRuntime.kt` 做了以下通用升级：
- **递归父能力准入**（`MetaComposition.kt#L291-L318`）：允许已激活的教学叶能力与已持久化组合能力（`origin == x10_typed_persisted` 且 `level < maxRecursionLevel`，当前 `maxRecursionLevel = 2`）共同进入候选库；同时递归收集活跃传递依赖（`transitiveActive`），确保 B0 类型检查器与解释器逐层校验每个祖先的活跃钉扎与 `ActivationGate`。
- **语义槽位契约过滤**（`SlotSemantics` / `TypedSemanticProfile`）：校验输入槽位、桥接输出→输入槽位、目标输出槽位的 `(role, unit, scope)` 兼容性，阻断同型异义干扰项；若过滤后仍存在多个等价语义候选，严格保守拒绝（`COMPETING_TYPED_COMPOSITIONS`），绝不随意挑一。
- **真实两级父消费追踪**（`MetaParentUse(pin, depth, origin)`）：解释器执行后收集真实活跃依赖树，向 FDA 轨迹写入 `CAPABILITY-SNAPSHOT`（含 `id | version | depth | origin | sha256`），明确区分 `depth=2`（祖先叶能力 `A, B`）与 `depth=1`（直接父能力 `C, D`）。
- **严格传递撤销与显式重绑**：撤销祖先 `A v1` 后，`C v1` 与 `E v1` 的依赖树均触发 `dependency_revoked`；恢复 `A v2` 后，`C v1` 与 `E v1` 因固定钉扎 `A@1` 仍保持阻断（拒绝静默漂移）；仅当显式重绑并验证新版本 `C v2` 与 `E v2` 后，新版本才以 `(A@2, B@1, C@2, D@1)` 执行。

---

## 2. 独立进程外实验结果（A8）

所有实验均由独立 Python 评估器 `evaluators/run_oa_fusion_02_eval.py` 在候选冻结（`2074842a60b47b259ddc1dc0ce74bb74aee4d989`）后于 JDK 28 EA 进程外驱动 `oa-fusion-spring.jar` 与 `oa-fusion-runtime.jar` 执行，预测与独立 Python oracle 比对（原始数据见 `evidence/EVALUATION_SUMMARY.json` 及 `evidence/eval-run/a8_recursive/`）。

### 2.1 实验链 1：热工报警两级递归组合 + 同型异义压力干扰库

- **签名流**：`A: Int64[raw_temp, celsius] -> Int64[cal_temp, celsius]`；`B: Int64[cal_temp, celsius] -> String[band, category]`；`D: (String[band, category], Bool3[armed, flag]) -> Bool3[alarm, flag]`。
- **同型异义干扰能力（同库共存）**：`pressure-cal: Int64[raw_pressure, kpa] -> Int64[cal_pressure, kpa]` 与 `pressure-band: Int64[cal_pressure, kpa] -> String[pband, category]`（程序类型与 `A/B` 完全相同，但语义单位/角色/作用域不同）。

| 阶段 | 执行方式与输入条件 | 实测结果 | 证据摘要 |
|---|---|---|---|
| 1. 教学叶能力与干扰项 | Spring JAR `meta-capability teach` 5 个能力（含 2 个压力干扰项） | **5/5 ACTIVE** | 各自 4 例校验通过 |
| 2. 一级自主组合 `C = A + B` | 6 个未见输入（`80,60,45,25,0,95`），普通 `compose` 请求 | **6/6 正确** | 成功排除 `pressure-cal`/`pressure-band` |
| 3. 持久化 `C v1` | 仅提供 4 条**无标签输入**（零金标），`meta-capability persist thermal-band-c 1` | **ACTIVE** | `sha256=9ef3c528...` |
| 4. 二级自主递归组合 `E = C + D` | 8 组未见 `(raw, armed)` 留出对，直接复用持久化 `C v1` | **8/8 正确** | 独立 oracle 100% 一致 |
| 5. 两级父消费 FDA 追踪 | 逐条检查 8 份追踪 TSV 中 `CAPABILITY-SNAPSHOT` | **8/8 全命中** | 见下表 4 条真实父快照 |
| 6. 持久化 `E v1` | 4 条无标签输入，`meta-capability persist thermal-alarm-e 1` | **ACTIVE** | `sha256=4d1ac2e1...` |
| 7. 撤销祖先 `A v1` | `meta-capability revoke thermal-cal 1` 后调用 `C v1` 与 `E v1` | **双双阻断** | `C v1`: `REJECTED/dependency_revoked`；`E v1`: `REJECTED/dependency_revoked` |
| 8. 恢复 `A v2`（未重绑） | `meta-capability restore thermal-cal 1 2` 后调用 `C v1` 与 `E v1` | **双双保持阻断** | 零静默升级：`C v1` 与 `E v1` 仍为 `dependency_revoked` |
| 9. 显式重绑 `C v2`（未重绑 E） | `persist thermal-band-c 2` 后调用 `C v2` 与 `E v1` | **`C v2` 恢复，`E v1` 仍阻断** | `C v2`: `OK:critical`；`E v1`: `REJECTED/dependency_revoked` |
| 10. 显式重绑 `E v2` + 独立 CLI 重开 | `persist thermal-alarm-e 2` 后用**独立进程 CLI JAR** 重开 SQLite 跑 8 组未见对 | **8/8 正确** | 钉扎精确为 **`(A@2, B@1, C@2, D@1)`** |

实测二级父消费 FDA 轨迹样本（`evidence/eval-run/a8_recursive/e_auto_1.trace.tsv`）：
```text
id=thermal-cal|version=1|depth=2|origin=x10_typed_teaching|sha256=18d5e44e860de9fb0a31fe40d6ec4e4c53dacf50ecd70bf5deb06c6dcfb83553
id=thermal-band|version=1|depth=2|origin=x10_typed_teaching|sha256=47271eb270cc8165e80bc6b0c923c65921feca2c138f2bcdb955c22e82b515e1
id=thermal-band-c|version=1|depth=1|origin=x10_typed_persisted|sha256=9ef3c5284ddee280244c8c77669a4cbd4605f951535881384b2bca047a897816
id=thermal-dispatch|version=1|depth=1|origin=x10_typed_teaching|sha256=89d6db72429f3d2fba4b3ece4a85d371c73d7635d3cd2426d72321554f35e2ca
```

显式重绑 `E v2` 后跨进程 CLI 重开轨迹样本（`evidence/eval-run/a8_recursive/e2_rebound.trace.tsv`）：
```text
id=thermal-cal|version=2|depth=2|origin=x10_typed_teaching|sha256=18d5e44e860de9fb0a31fe40d6ec4e4c53dacf50ecd70bf5deb06c6dcfb83553
id=thermal-band|version=1|depth=2|origin=x10_typed_teaching|sha256=47271eb270cc8165e80bc6b0c923c65921feca2c138f2bcdb955c22e82b515e1
id=thermal-band-c|version=2|depth=1|origin=x10_typed_persisted|sha256=176811547884322d8ef3b336fd0195c78644eea8117a4a008e4e0a28acac1bc7
id=thermal-dispatch|version=1|depth=1|origin=x10_typed_teaching|sha256=89d6db72429f3d2fba4b3ece4a85d371c73d7635d3cd2426d72321554f35e2ca
```

### 2.2 实验链 2：异构配额审批链（验证非单一签名）
- **签名流**：`quota-limit: String[tier_code] -> Int64[quota_limit, units]`；`quota-check: (Int64[quota_limit, units], Int64[requested, units]) -> String[verdict]`；`quota-approve: String[verdict] -> Bool3[approved]`。
- **实测结果**：一级组合 `quota-c v1` 无标签持久化 **`ACTIVE`**（`sha256=db3932dd...`）；二级组合 `E = quota-c + quota-approve` 在 6 组未见 `(tier, req)` 对上独立 oracle 评估 **6/6 正确**。

### 2.3 负控实验：同型同义竞争候选保守拒收
- 在独立库 `chain3_ambig.sqlite` 中同时激活两个具有完全相同程序类型与语义槽位契约、但输出语义冲突的候选 `thermal-cal-a1` 与 `thermal-cal-a2`。
- 调用 `compose thermalBand(...)` 时，系统返回 **`UNRESOLVED / COMPETING_TYPED_COMPOSITIONS`**，拒绝猜测执行（对应单元测试 `RecursiveCompositionTest.competingIdenticalSemanticCandidatesAreConservativelyRejected` 同步通过）。

---

## 3. 科学边界与诚实限制

1. **受控深度与结构**：当前递归组合上限为 `maxRecursionLevel = 2`，每级为二元串联流水线（单桥接参数），不构成任意图结构的通用自动编程或自举演化。
2. **显式语义契约前提**：语义过滤依赖教学与查询时声明的 `role/unit/scope` 槽位标签；当两个候选具备完全相同的类型与语义标签时，系统按设计保守拒绝，而非自行消歧。
3. **开发单测原始失败记录**：开发迭代期间（封存前），`RecursiveCompositionTest` 中竞争候选测试曾因测试夹具写成常量函数 `Expr.Const(1)` 被 B0 反退化验证门禁拒绝（符合安全预期），修正测试夹具为非退化条件函数后通过。
