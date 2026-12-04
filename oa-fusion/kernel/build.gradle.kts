// Codex, 2026-12-04. Dependencies of the imported B0 registry and typed kernel.
dependencies {
    add("implementation", "org.jetbrains.kotlinx:kotlinx-serialization-json:" + providers.gradleProperty("oaSerializationVersion").getOrElse("1.9.0"))
    add("implementation", "org.xerial:sqlite-jdbc:" + providers.gradleProperty("oaSqliteVersion").getOrElse("3.50.3.0"))
}