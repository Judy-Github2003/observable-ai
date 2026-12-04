// Codex, 2026-12-04. Assemble the isolated OA-FUSION-01 build; retain the approved fallback profile.
import org.jetbrains.kotlin.gradle.dsl.JvmTarget
import org.jetbrains.kotlin.gradle.dsl.KotlinJvmProjectExtension

plugins {
    base
    kotlin("jvm") apply false
}

val oaJvm = providers.gradleProperty("oaJvm").orElse("21").map(String::toInt)
val oaKotlin = providers.gradleProperty("oaKotlinVersion").orElse("2.2.21")

subprojects {
    apply(plugin = "org.jetbrains.kotlin.jvm")
    extensions.configure<KotlinJvmProjectExtension> {
        jvmToolchain(oaJvm.get())
        compilerOptions.jvmTarget.set(oaJvm.map { JvmTarget.fromTarget(it.toString()) })
    }

    dependencies {
        add("testImplementation", "org.jetbrains.kotlin:kotlin-test-junit:${oaKotlin.get()}")
    }

    tasks.withType<Test>().configureEach {
        testLogging { events("failed", "skipped") }
        systemProperty("file.encoding", "UTF-8")
    }
}