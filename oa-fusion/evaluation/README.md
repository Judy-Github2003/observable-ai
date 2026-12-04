# OA-FUSION-01 独立 Kotlin/JVM 评估

评估模块只使用 Kotlin 标准库和 JDK。学生运行入口通过一个独立 JVM 子进程启动。子进程的命令行只接收干预参数、试题和预测文件位置、可选的只读资产位置。评分读取冻结黄金数据之前，所有采集阶段的候选子进程已经退出。

## 复跑

在项目根用 Gradle 运行 evaluation 的 installDist，或者使用同一锁定 JVM 与 Kotlin 编译生成 evaluation 的应用类。以下命令中的环境变量应指向真实绝对路径。

~~~powershell
.\gradlew.bat :evaluation:installDist
$Eval = (Resolve-Path '.\evaluation\build\install\evaluation\bin\evaluation.bat').Path
& $Eval prepare 'C:/workspace/oa-private-freeze'
& $Eval run 'C:/jdk/bin/java.exe' 'C:/workspace/oa-fusion.jar' 'C:/workspace/oa-private-freeze' 'C:/workspace/oa-evidence' --switches 'GSC-INPUT,STCN-SEG,SSE-LEX,SSE-POS,GSC-CHART,GSC-VALID,SCVC-SEM,SL2-EVENT,L2G-BRIDGE,ES-FORMAL'
~~~

需要历史 SQLite 或词法资产时，传入获准的只读路径参数 --lexical 和 --knowledge。所有干预臂使用同一资产配置，除非将该资产机制列为被干预对象。用 --mechanisms 指向每行一个机制 ID 的文件，可展开原清单中尚无运行机会的机制。--panels 可精确选择 G0,G1,G2,D，--timeout 是单进程时间窗。新执行使用独立输出目录，冻结目录内容由 SHA-256 校验。

## 结果含义

|文件|记录|
|---|---|
|freeze.tsv|冻结时每个学生输入和独立金标的摘要及数量|
|RUN_RECEIPT.json|候选 JAR 摘要、运行臂数量、可测数量、恢复、新 JVM sham 及观测开关等价|
|G0/G0_OPPORTUNITIES.tsv|基于题域预登记的机制机会和真实观测、生产、消费|
|各面板的 FDA_EXECUTION_GRAPH.json|完整机器可读事件、显式消费边、无法匹配的引用、顺序与输出标识检查|
|G1/G1_ABLATION_MATRIX.tsv|安全完整与真实禁用/替代配对、每条作用可识别性、正确率方向、置信区间|
|G2/G2_INTERACTION_MATRIX.tsv|合法四臂比较。只有 A 与 B 在各自独立臂仍有真实调用时才估计交互|
|D/D_D2_VALIDATION_RECEIPT.tsv|外部独立对象、篡改类型、结果、明确零搜索证据及搜索轨迹|
|各面板和臂的 scored.tsv、METRICS.tsv|逐个预测和裁决、宏观与微观结果、误接纳/误拒绝、延迟分位和过程墙时|

G0/G1/G2 的数量变体按模板簇估计区间。在同一 Windows 账户下执行，进程隔离已经使用，操作系统级权限与网络隔离仍为部分覆盖。恢复臂在新的进程中恢复运行配置并重放相同冻结输入，单 JVM 内学习状态的撤销由单独的学习回执验证。随机单机制臂选择一项实际可禁用机制，随机种子固定，sham 同配置复跑。资源报告本轮记录测得的 JVM 子进程墙时和学生每题报告时间。未测 CPU 和内存单列。已冻结金标与生成器仅供独立评估，部署运行时不依赖该模块。
