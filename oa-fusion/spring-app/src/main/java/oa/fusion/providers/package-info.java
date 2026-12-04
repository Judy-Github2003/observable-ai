// Gemini 4 Neon, 2026-12-04. Explicit Spring Modulith module boundary for capability providers.
@org.springframework.modulith.ApplicationModule(
    displayName = "OA Mechanism Providers and Extension Registration",
    allowedDependencies = {"contract", "kernel", "runtime"}
)
package oa.fusion.providers;
