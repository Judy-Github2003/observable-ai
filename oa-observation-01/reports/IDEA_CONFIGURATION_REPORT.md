# IDEA MCP 配置现场报告

## 当前实例与已认证范围

本次握手返回 IntelliJ IDEA MCP Server 2026.3.1，协议 2025-03-26，HTTP 流式地址是 http://127.0.0.1:64342/stream。工具清单包含 93 项，未分页。直接工具和 execute_tool 路由都通过了 get_project_modules 实测。Codex 本会话的工具目录未出现单独的 IDEA 工具前缀。本次会话经程序化 MCP 客户端直接发送 JSON-RPC 请求，项目操作仍由 IDEA 执行。

| 配置维度 | 本次读到的现场数据 | 后续验证点 |
| --- | --- | --- |
| 目标源码 | GitHub PR #24 是草稿，源提交 4728f7fe253330d443d3ae690f16d7d5cd218a1d。IDEA 当前可见的工程是早一轮的 build/oa-fusion-01/worktree/oa-fusion。 | 从冻结提交建立观察工作树，确认 IDEA 已打开该工作树内的 oa-fusion Gradle 根。 |
| VCS 和模块 | 请求 4 显示根、kernel、language、runtime、evaluation 五个模块。请求 23 识别 Git 根为 ..；请求 27 显式使用 .. 被路径校验拒绝；请求 28 的自动发现返回 research/oa-fusion-01，所查已跟踪变更为 0。 | 先自动发现，再检查实际根与 SHA。旧窗口的干净状态只覆盖这个窗口的工作树。 |
| Gradle 项目设置 | 请求 24 的 .idea/gradle.xml 显示 linkedExternalProjectsSettings 指向 $PROJECT_DIR$，gradleJvm 名称 openjdk-24。26 的 Wrapper 指向 Gradle 8.14.6。 | 两个值分别是配置和分发指定值。没有本次 Gradle daemon 进程版本证据。冻结 01R 的构建专用配置为 JDK 27 + Gradle 9.9.3。 |
| Project SDK 与 JBR | 请求 25 的 .idea/misc.xml 只展示 ExternalStorageConfigurationManager。29 未能读取 .idea/modules.xml。全局配置值及当前进程的确切 JBR 没有独立回执。 | 在独立项目里核对 Project SDK、Gradle JVM、Java/Kotlin target、运行时 JDK。每项独立截图或 MCP 文件/执行回执。 |
| 运行配置 | 请求 14 无具名配置。9 和 15 对 Main.kt 与 KernelTest.kt 也未发现运行点。负控 16 正确发现不存在的配置。 | 避免推断目标工程的授权、配置或索引状态。先导入观察项目并读取运行点和 supportsDynamicLaunchOverrides。 |
| Debugger | xdebug 和 jvm_debug 系列直接暴露。21 显示会话列表为空，22 读到四个用户默认异常断点，其中一个启用。 | 可见能力和活跃会话分别记录。保留用户现有配置和断点。 |

## 配置恢复与启动前置条件

本轮已经执行的 MCP 检查均为只读或安全负控。未对旧 IDE 工程、默认断点、全局设置或冻结源码做配置写入。可逆的观察项目配置操作尚需可执行的独立工程，之后在单独目录完成允许的配置备份、写入读回和删除验证。

当前 01R 与观察目标均未通过 projectPath 路由。现有工程通过 IDEA MCP 的集成终端启动控制入口三次，均在外层超时，无终端退出码。现有官方证据表明启动可能要求界面确认。此次根因没有获得 IDE 确认回执。观察工作树创建、目标原生配置辨识和项目级更改均未开始。

## 资料版本

01R 锁定版本和回执复用本机 PRESTART 技术资料库，现场设置和可见工具以本次 MCP 回执为准。在线补查为 IntelliJ IDEA 2026.3 文档及 JetBrains 工具页。

- [MCP Server 与客户端配置](https://www.jetbrains.com/help/idea/mcp-server.html)
- [Gradle 设置](https://www.jetbrains.com/help/idea/gradle-settings.html)
- [Agentic Debugging](https://www.jetbrains.com/help/idea/agentic-debugging.html)
- [MCP 工具清单](https://support.jetbrains.com/hc/en-us/articles/40158173063186-MCP-Available-Tools)
