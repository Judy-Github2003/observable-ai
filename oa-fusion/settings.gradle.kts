pluginManagement {
    repositories {
        mavenCentral()
        gradlePluginPortal()
    }
    plugins {
        kotlin("jvm") version providers.gradleProperty("oaKotlinVersion").getOrElse("2.2.21")
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { mavenCentral() }
}

rootProject.name = "oa-fusion"
include("kernel", "language", "runtime", "evaluation")
if (providers.gradleProperty("oaSpring").getOrElse("false").toBoolean()) include("spring-app")