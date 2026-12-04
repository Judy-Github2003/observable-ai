# IDEA MCP 构建、运行、测试、调试与诊断回执

| 检查 | 状态 | 实际证据或完成门槛 |
| --- | --- | --- |
| I0 本机连接、工具与路由 | PASS | 握手 1，直接模块 4，路由复验 17，符号 13。目标未打开负控 3、5、6。 |
| I1 运行配置及 SDK 识别 | PARTIAL | 配置读取 24–26。具名配置和源运行点 9、14、15 为空。当前项目没有可用于实测临时覆盖的已发现目标。观察项目设置和恢复留待权限解除。 |
| 流程门禁 | BLOCKED | 预检 7、8、31 外层分别等待 45、25、49 秒，未取得终端退出码或预检文本。缺少本轮授权登记及真实同步回执。 |
| I2 原生增量构建 | NOT_RUN | 原生 build_project schema 仅能指定项目、重建选项、文件和等待时长。需隔离工程内先核验 Gradle 委托、JVM、实际任务及新产物位置。 |
| I2 锁定版构建及定向测试 | BLOCKED | 没有新的 Gradle 9.9.3/JDK 27 运行配置。现有可见的构建配置显示 openjdk-24 与 Wrapper 8.14.6。截止记录时通过终端的控制入口也无回执。 |
| I3 四域、负例、评估器和消融观察 | NOT_RUN | 请求 16 的不存在配置仅验证负控。观察措辞与预算已预登记在小面板，本轮无实际答复与重新评分。 |
| I4 调试 | PARTIAL | 21、22 为状态及断点读取。实际启动、暂停、栈、帧变量、单步及清理属待测；收尾请求 33 再次返回空会话列表。 |
| I5 文件与符号诊断 | PARTIAL | 13 执行符号解析成功。12、19 的结构化结果显示 timedOut=true。20 的调用分析文本明确超时。18 安全地拒绝不存在的项目内文件。 |

## 已发现的工具调用次序

隔离工程可见后，使用项目路径调用 get_project_modules、get_repositories，再用 get_run_configurations 按项目及 Main.kt、KernelTest.kt 检索目标。对明确返回 supportsDynamicLaunchOverrides=true 的配置，可将本次参数交给 execute_run_configuration。通过实际 output、exitCode 及 fullOutputPath 判定结果。配置为空或值不明时保留阻塞。对 build_project 需保存 isSuccess、problems、timedOut，并另做 JVM 与产物校验，避免把仅有的构建结果面板当成锁定版 Gradle 证据。

调试只在隔离工程进行。先查询 xdebug_list_breakpoints 和 get_run_configurations，选一个既有源码语句计入 1-based line，以 xdebug_set_breakpoints 记录返回的 ID。用 xdebug_start_debugger_session 启动。确认暂停后读取 xdebug_get_stack、xdebug_get_frame_values 和线程，按 sessionId 用 STEP_OVER 或 STEP_INTO，记录暂停点改变。最后 RESUME 或 STOP，复核会话状态和断点账本，移除自己新增的 ID。

若原生入口缺少明确的正式 Gradle 参数，IDEA MCP 集成终端可在权限生效后显式指定前轮已有的 Gradle 9.9.3 发行版与 JDK 27、独立缓存及工作目录，运行 :kernel:test :language:test :runtime:standaloneJar :spring-app:bootJar。Spring verify-modules 使用 JDK 27；冻结应用观测复用 JDK 28 EA。两者写入独立输出，先锁定 01R 基线 JAR SHA，再取观察构建产物 SHA。

本轮所有工程类调用已保留在 MCP_CALLS.jsonl。未取得结果的 terminal 请求无退出码。历史 JDK、Spring、算法和评分的结果仍来自既有回执，未计入本轮成功执行次数。
