# IDEA MCP 工程规范（P0 落实稿）

## 执行入口

运行、构建、测试、调试、工程配置和诊断从 IDE 所暴露的 MCP 发起。先选择原生工具（NATIVE_MCP）。原生 schema 无法表达确定的合法操作时，才使用 IDE 自己的 execute_terminal_command（MCP_TERMINAL），并记缺失的原生能力、权限和真实命令。工程项目定位、产物校验、任务治理及交付归档也通过这个经过记录的入口。遇到不可用、无权限或未完成确认时，挂起受影响执行线，继续独立的材料复核。

连接只使用 IDEA 设置中实际显示的本地端点。客户端按 MCP 协议初始化、发送 initialized、发现工具，随后明确传入工程根 projectPath。当前实测 HTTP Stream 是 127.0.0.1:64342/stream，版本 2025-03-26。直接工具和 execute_tool 路由都可存在。路由使用实际发现的工具名作为 command；逐项核对 schema，避免把 CLI 的 --help 习惯套在路由上。连接首次启用、IDE 自身批准、公钥或客户端权限更改属于明确的启动步骤，使用现有项目级权限。

## 操作顺序

1. 先匹配任务、冻结 SHA、IDEA 已打开的项目以及 VCS 根。用 get_project_modules、get_repositories 和 get_run_configurations 交叉验证 Gradle 根。冻结基线只读。为编译、断点、配置写入使用独立可逆目录和两个分开的产物路径。
2. get_run_configurations 不带 filePath 时列出具名配置，带 filePath 时列出真实 runPoints。execute_run_configuration 使用配置名，或一对 filePath 与 line。只在当前返回逐项支持的动态覆盖上发送 programArguments、workingDirectory、envs。完成后重读配置，确认临时值没有持久化。
3. build_project 的当前 schema 有 rebuild、filesToRebuild、timeout、projectPath。它的返回包含 problems、isSuccess、timedOut。锁定 Gradle 的任务、daemon JDK、Kotlin 版本、目标字节码和新制品哈希应另行验证。原生工具不足时，才使用获准的 IDEA 集成终端运行已审定的 Gradle 入口。
4. JVM Debug 从实际 xdebug_list_breakpoints、get_run_configurations 和工具 schema 起步。记录原有断点，给独立观察配置设一条已确认的真实源码断点。启动后按 sessionId 验证暂停、读取栈和有限帧变量、单步并复查位置。仅停止本轮创建的会话，仅删除本轮新增断点。保留现场的用户断点。观察不修改变量、不求值可能产生副作用的表达式。
5. 诊断同时记录工具层、内层状态和受影响面。MCP HTTP 200、JSON-RPC 无错误、IDE 超时标志、真实进程退出码、评估判定是不同证据。进程启动和成功分别记。非零退出、timeout、输出截断、尚在运行分别处理。需确认的动作由 IDEA 自己呈现授权内容。
6. 每次操作记录时间、请求 ID、模式、项目、工具、脱敏参数与响应、耗时、进程结果、版本、记录限制和后续处置。读取原始日志时按最小范围获取完整输出，把环境变量值、凭据、私有目录和临时会话敏感标识剔除。引用官方说明时分别标明本机复验状态。

## 当前基线与官方依据

OA-FUSION-01R 的冻结组合为 Gradle 9.9.3、Kotlin 2.5.0、JDK 27 daemon、JVM 27 字节码、JDK 28 EA 运行、Spring Boot 4.2.0。JDK 27 的模块检查是当前已验证基准。采用全新项目配置前应再用 IDEA MCP 实测。README、端口和工具清单仅建立发现与配置支持，工具版本与执行验证分别记录。

- [IntelliJ IDEA 2026.3 MCP Server](https://www.jetbrains.com/help/idea/mcp-server.html)
- [JetBrains MCP Available Tools](https://support.jetbrains.com/hc/en-us/articles/40158173063186-MCP-Available-Tools)
- [IntelliJ IDEA 2026.3 Agentic Debugging](https://www.jetbrains.com/help/idea/agentic-debugging.html)
- [Codex MCP 指南](https://developers.openai.com/codex/mcp)
