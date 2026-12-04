# OA-FUSION-01 工具链

正式目标为 OpenJDK 27.0.1.1+4 构建，OpenJDK 28-ea+26 应用，Gradle 9.9.3、Kotlin 2.5.0、Spring Boot 4.2.0、Framework 7.1.0、Modulith 2.2.0。正式候选默认不启用 preview。先验 27 字节码，再单独验证 28。

本构建默认实现批准的临时研发基线 Gradle 8.14.6、Temurin 21、Kotlin 2.2.21。支持通过 -PoaJvm=27、-PoaKotlinVersion=2.5.0 和 -PoaSpring=true 选择验证组合。Gradle 9.9.3 用经 SHA-256 校验的独立安装启动。若候选失败，使用实际兼容报告中的边界和恢复条件。

核对依据是本机 PRESTART 版本化技术资料库的版本锁、增量发布调查、真实探针和厂商兼容矩阵。Gradle 9.9.3 官方 daemon 上限为 JDK 27，Spring Boot 4.2.0 官方运行上限为 JDK 27。KGP 2.5.0 明列完整支持至 Gradle 9.8.1。平台、Gradle daemon、编译目标与应用运行各自记录实际值。