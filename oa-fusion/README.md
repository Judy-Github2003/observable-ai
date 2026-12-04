# OA-FUSION-01R Kotlin/JVM

新的独立构建从冻结 GSC01 谱系提取历史 Kotlin 源、语言规则和测试证据。共享 JVM 运行时支持数学、逻辑、受限程序和有限规范中文。语言输出以带实体、单位和精确数量的目标进入同一算术内核。独立评估依赖独立进程协议，构建图中无应用依赖。

## 构建

本机临时基线可直接用 Gradle 8.14.6 Wrapper、JDK 21、Kotlin 2.2.21。使用已核验的 Gradle 9.9.3/JDK 27 后，可构建目标配置和 Spring 外壳。

~~~powershell
gradle -PoaJvm=27 -PoaKotlinVersion=2.5.0 -PoaSqliteVersion=3.54.1.0 -PoaSerializationVersion=1.13.0 -PoaSpring=true :kernel:test :language:test :runtime:standaloneJar :spring-app:bootJar :evaluation:installDist
java -jar runtime/build/libs/oa-fusion-runtime.jar run MATH '9007199254740993 - 2'
java -jar runtime/build/libs/oa-fusion-runtime.jar run SEMANTIC '甲有5个苹果，给了乙2个苹果。甲现在有多少个苹果？'
java -jar runtime/build/libs/oa-fusion-runtime.jar run LOGIC 'true AND (false OR true)'
java -jar runtime/build/libs/oa-fusion-runtime.jar run CODE 'LET x = 5 IN x - 2'
java -jar spring-app/build/libs/spring-app.jar verify-modules
~~~

## 运行边界与重放

batch 接收 UTF-8 TSV，表头为 id、domain、args。状态、值、错误原因和运行纳秒输出到预测表。独立评估程序同一候选可多次启动；各臂的组断和恢复在单独子进程复现。源代码目录 evaluation 说明冻结输入、独立 oracle 和回执。--disable 对安全边界按 fail-closed 或拒绝请求处理。教学的 learning-demo 使用新目录，输出提案、验证、激活、三域调用、撤销拒用、恢复和 outbox。

--lexical、--knowledge 和 --memory 仅接受显式本机资产路径。冻结库只读打开，许可名单按来源限制。AS-SRL 返回的本机元数据只作为上下文证据。V1 原始记忆输出证据标识，保留未核验状态。私有库、模型、冻结金标以及治理凭据均不属于运行制品。纯代码入口采用受限表达式和预设运算，不执行任意宿主代码。

## 01R 普通请求

```powershell
java -jar runtime/build/libs/oa-fusion-runtime.jar run MATH 'derive Density(drill-pin) from Mass(drill-pin)=11.4 kg;Volume(drill-pin)=0.0019 m3'
java -jar runtime/build/libs/oa-fusion-runtime.jar run MATH 'predict 7 from 0:1,2:13,3:28,4:49'
java -jar runtime/build/libs/oa-fusion-runtime.jar run SEMANTIC 'STRICT::甲有10个苹果。乙有1个苹果。甲给了乙2个苹果。甲给了乙3个苹果。甲现在有多少个苹果？'
java -jar runtime/build/libs/oa-fusion-runtime.jar run SEMANTIC '台灯是一种灯具。'
```

`SEMANTIC` 默认使用 `CONTEXTUAL`。`STRICT::` 要求显式必要角色，`TEACHER::词|词|标点` 使用经原文对齐的教师切分。数量计划是单次请求的假设状态，未知的期初数量无法当作零。分类、位置和属性是只读结构，作用域仍受原文证据限制。

数学 `indicator purpose(key=value,...)`、逻辑 `query purpose(key=value,...)`、代码 `return purpose(key=value,...)` 从一个版本登记表绑定活动能力。缺少证据、参数类型不匹配、出现不同能力内容的竞争时保留未决。独立学习批处理用 `--training` 指向含 `id、purpose、partition、fields、expected` 五列的 TSV，`TRAIN` 和 `VERIFY` 的组合必须分离。`--phase` 支持 `EMPTY`、`ACTIVE`、`REVOKED`、`RESTORED`、`FEEDBACK`、`SHAM`。`--learning-algorithm` 支持 `V2` 和 `HISTORICAL`。默认使用临时隔离数据库。显式 `--state FILE` 才保存可供今后 `run --state FILE ...` 使用的活动能力状态。能力状态文件必须使用本工程 SQLite 格式。

01R 轨迹在前八列后追加 `operation_id`、`parent_operation_id`、`producer_refs`、`output_ref` 和 `content_sha256`。发生 ID 标识一次操作，内容哈希允许重复。轨迹包含实际拒绝、未决输出和计算过但未选的语言路径。

## 来源及覆盖

kernel/SOURCE_IMPORT_MAP.csv 和 language/evidence/source-import.json 保存移植出处。部分历史机制是提取共享接口或受控备选。有关覆盖、实效、负控、安全中止与具体追加范围，以结果包的 MECHANISM_DISPOSITION.csv 和 PYTHON_MIGRATION_MATRIX_UPDATED.csv 为准。所得科研效应受到目标样本、候选路径、资料完整性和适用域约束。
