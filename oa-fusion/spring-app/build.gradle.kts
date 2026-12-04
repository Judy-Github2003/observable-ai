// Codex, 2026-12-04. Optional Spring Boot application shell using the same JVM runtime.
// Gemini 4 Neon, 2026-12-04. OA-FUSION-02 P2: real Spring DI, Modulith 2.2.0 module boundaries,
// and post-commit lifecycle event consumers; pure Kotlin core stays Spring-free.
plugins {
    id("org.springframework.boot") version "4.2.0"
    application
}

application { mainClass.set("oa.fusion.spring.BootMainKt") }
springBoot { mainClass.set("oa.fusion.spring.BootMainKt") }

dependencies {
    implementation(project(":kernel"))
    implementation(project(":language"))
    implementation(project(":runtime"))
    implementation(platform("org.springframework.boot:spring-boot-dependencies:4.2.0"))
    implementation("org.springframework.boot:spring-boot-starter")
    implementation("org.jetbrains.kotlin:kotlin-reflect:" + providers.gradleProperty("oaKotlinVersion").getOrElse("2.2.21"))
    implementation("org.springframework.modulith:spring-modulith-api:2.2.0")
    implementation("org.springframework.modulith:spring-modulith-core:2.2.0")
}

// Keep JUnit 4 test classpath aligned with the offline-cached hamcrest-core 1.3 artifact
// rather than spring-boot-dependencies BOM's uncached hamcrest 3.0 upgrade.
configurations.matching { it.name.startsWith("test") }.configureEach {
    resolutionStrategy {
        force("org.hamcrest:hamcrest-core:1.3")
    }
}
