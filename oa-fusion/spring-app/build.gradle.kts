// Codex, 2026-12-04. Optional Spring Boot application shell using the same JVM runtime.
plugins {
    id("org.springframework.boot") version "4.2.0"
    application
}

application { mainClass.set("oa.fusion.spring.BootMainKt") }
springBoot { mainClass.set("oa.fusion.spring.BootMainKt") }

dependencies {
    implementation(project(":runtime"))
    implementation(platform("org.springframework.boot:spring-boot-dependencies:4.2.0"))
    implementation("org.springframework.boot:spring-boot-starter")
    implementation("org.jetbrains.kotlin:kotlin-reflect:" + providers.gradleProperty("oaKotlinVersion").getOrElse("2.2.21"))
    implementation("org.springframework.modulith:spring-modulith-core:2.2.0")
}