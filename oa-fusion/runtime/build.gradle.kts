// Codex, 2026-12-04. CLI package and the shared database adapter.
plugins { application }

application { mainClass.set("oa.fusion.runtime.MainKt") }

dependencies {
    implementation(project(":kernel"))
    implementation(project(":language"))
    implementation("org.xerial:sqlite-jdbc:" + providers.gradleProperty("oaSqliteVersion").getOrElse("3.50.3.0"))
}

val runtimeClasspath = configurations.runtimeClasspath.get()

val standaloneJar = tasks.register<Jar>("standaloneJar") {
    dependsOn(tasks.classes)
    from(sourceSets.main.get().output)
    archiveFileName.set("oa-fusion-runtime.jar")
    duplicatesStrategy = DuplicatesStrategy.EXCLUDE
    manifest.attributes(mapOf("Main-Class" to application.mainClass.get(), "Multi-Release" to "true"))
    from(runtimeClasspath.map { if (it.isDirectory) it else zipTree(it) })
    exclude("META-INF/*.SF", "META-INF/*.RSA", "META-INF/*.DSA")
}
tasks.assemble { dependsOn(standaloneJar) }
