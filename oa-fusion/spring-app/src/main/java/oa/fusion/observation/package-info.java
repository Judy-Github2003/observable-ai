// Gemini 4 Neon, 2026-12-04. Explicit Spring Modulith module boundary for observation.
@org.springframework.modulith.ApplicationModule(
    displayName = "OA Observation and Post-Commit Lifecycle Events",
    allowedDependencies = {"contract", "runtime"}
)
package oa.fusion.observation;
