// Gemini 4 Neon, 2026-12-04. Explicit Spring Modulith module boundary for Spring Boot host orchestration.
@org.springframework.modulith.ApplicationModule(
    displayName = "OA Spring Modulith Host Shell",
    allowedDependencies = {"contract", "runtime", "observation", "providers"}
)
package oa.fusion.spring;
