// Codex, 2026-11-30. Versioned assemblies independent of semantic selection.
package ioc

import java.lang.ref.WeakReference
import java.lang.management.ManagementFactory
import java.math.BigDecimal
import java.net.URLClassLoader
import java.nio.file.Files
import java.nio.file.Path
import java.security.MessageDigest

interface Registry : AutoCloseable {
    fun ids(): Set<String>
    fun get(id: String): Ability?
    fun isClosed(): Boolean
}
interface RegistryFactory {
    fun make(entries: List<Registration>): Registry
    fun frameworkProbe(): Row
}

fun checksum(bytes: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
fun methodHash(component: Ability): String {
    val type = component.javaClass
    val member = "/" + type.name.replace('.', '/') + ".class"
    return type.getResourceAsStream(member)?.use { checksum(it.readBytes()) }
        ?: throw IllegalStateException("Missing method bytecode for " + type.name)
}

class DirectRegistry(entries: List<Registration>) : Registry {
    private var closed = false
    private val factories = entries.associateBy { it.id }.toMutableMap()
    private val instances = mutableMapOf<String, Ability>()

    init { require(factories.size == entries.size) }

    @Synchronized override fun ids(): Set<String> = factories.keys.toSet()
    @Synchronized override fun get(id: String): Ability? {
        check(!closed)
        val factory = factories[id] ?: return null
        if (factory.prototype) return factory.factory()
        return instances.getOrPut(id, factory.factory)
    }
    @Synchronized override fun isClosed(): Boolean = closed
    @Synchronized override fun close() {
        if (closed) return
        for (item in instances.values) if (item is AutoCloseable) item.close()
        instances.clear()
        factories.clear()
        closed = true
    }
}

class DirectAssembly : RegistryFactory {
    override fun make(entries: List<Registration>): Registry = DirectRegistry(entries)
    override fun frameworkProbe(): Row {
        val entries = listOf(Registration("unit.m", ::Meter), Registration("unit.cm", ::Centimeter, true))
        val registry = make(entries)
        val singleton = registry.get("unit.m") === registry.get("unit.m")
        val prototype = registry.get("unit.cm") !== registry.get("unit.cm")
        val discovered = registry.ids().size
        registry.close()
        return mapOf("implementation" to "DirectRegistry", "singleton" to singleton,
            "prototype" to prototype, "providers_discovered" to discovered,
            "closed" to registry.isClosed(), "framework" to false)
    }
}

class Snapshot(val id: String, val active: Map<String, String>, val registry: Registry) {
    internal var pins = 0
    internal var retired = false
}

class ReleaseStore(private val factory: RegistryFactory, initialVersion: String = "") : AutoCloseable {
    private var generation = 0L
    private val installed = mutableMapOf(
        "unit.geshi" to linkedMapOf("v1" to Registration("unit.geshi", ::Geshi250),
            "v2" to Registration("unit.geshi", ::Geshi400)),
        "method.cylinder_volume" to linkedMapOf("v1" to Registration("method.cylinder_volume", ::CylinderVolume))
    )
    private val plugins = mutableMapOf<String, URLClassLoader>()
    private var current = build(if (initialVersion in setOf("v1", "v2"))
        mapOf("unit.geshi" to initialVersion) else emptyMap())

    private fun build(active: Map<String, String>): Snapshot {
        val specifications = baseDefinitions() + active.map { (id, v) -> installed.getValue(id).getValue(v) }
        val registry = factory.make(specifications)
        val versionHash = checksum(active.toSortedMap().toString().toByteArray(Charsets.UTF_8)).take(12)
        return Snapshot("s" + generation + "-" + versionHash, active.toMap(), registry)
    }

    @Synchronized fun pin(): Snapshot = current.also { it.pins++ }

    @Synchronized fun release(snapshot: Snapshot) {
        check(snapshot.pins > 0)
        snapshot.pins--
        if (snapshot.retired && snapshot.pins == 0) snapshot.registry.close()
    }

    fun <T> read(action: (Snapshot) -> T): T {
        val snapshot = pin()
        try {
            return action(snapshot)
        } finally {
            release(snapshot)
        }
    }

    @Synchronized fun versions(): Row = mapOf("snapshot_id" to current.id,
        "active" to current.active, "knowledge" to current.active)

    @Synchronized fun publish(operation: String, id: String, v: String, expected: String?): Row {
        if (expected != null && expected != current.id) {
            throw Failure("VERSION_CONFLICT", "Expected snapshot does not match current release")
        }
        val versions = installed[id] ?: throw Failure("MISSING_DEPENDENCY", "Untrusted or unknown teaching asset $id")
        if (operation != "revoke_knowledge" && v !in versions) {
            throw Failure("MISSING_DEPENDENCY", "$id version $v is not installed")
        }
        val before = current
        val active = before.active.toMutableMap()
        when (operation) {
            "inject_knowledge" -> {
                if (id in active) throw Failure("VERSION_CONFLICT", "$id is already active")
                active[id] = v
            }
            "replace_knowledge" -> {
                if (id !in active || active[id] == v) {
                    throw Failure("VERSION_CONFLICT", "Cannot replace inactive or identical release for $id")
                }
                active[id] = v
            }
            "revoke_knowledge" -> {
                if (v.isNotBlank() && active[id] != v) throw Failure("VERSION_CONFLICT", "Revoke version is not active")
                if (active.remove(id) == null) throw Failure("VERSION_CONFLICT", "$id is not active")
            }
            "restore_knowledge" -> {
                if (id in active) throw Failure("VERSION_CONFLICT", "$id is already active")
                active[id] = v
            }
            else -> throw Failure("TYPE_MISMATCH", "Unknown publication operation")
        }
        val previousGeneration = generation
        generation++
        val staged = try { build(active) } catch (error: Exception) {
            generation = previousGeneration
            throw error
        }
        current = staged
        before.retired = true
        if (before.pins == 0) before.registry.close()
        return mapOf("old_snapshot" to before.id, "new_snapshot" to staged.id,
            "previous" to before.active[id], "version" to active[id], "stable_id" to id,
            "old_context_closed" to before.registry.isClosed())
    }

    @Synchronized fun loadV3(): Row {
        if ("v3" in installed.getValue("unit.geshi")) {
            throw Failure("VERSION_CONFLICT", "Plugin version v3 is already installed")
        }
        val path = System.getProperty("ioc.plugin")?.let { Path.of(it).toAbsolutePath().normalize() }
            ?: throw Failure("MISSING_DEPENDENCY", "No trusted built plugin configured")
        val digest = Path.of(path.toString() + ".sha256")
        if (!Files.isRegularFile(path) || !Files.isRegularFile(digest)) {
            throw Failure("MISSING_DEPENDENCY", "Missing trusted plugin JAR or checksum")
        }
        val actual = checksum(Files.readAllBytes(path))
        if (actual != Files.readString(digest).trim().lowercase()) {
            throw Failure("PERMISSION_DENIED", "Plugin JAR checksum mismatch")
        }
        val parent = UnitKnowledge::class.java.classLoader
        val loader = URLClassLoader(arrayOf(path.toUri().toURL()), parent)
        try {
            val type = Class.forName("plugin.Geshi550", true, loader).asSubclass(UnitKnowledge::class.java)
            val constructor = type.getConstructor()
            val example = constructor.newInstance()
            if (type.classLoader !== loader || example.id != "unit.geshi" || example.version != "v3" ||
                example.centimeters <= BigDecimal.ZERO || example.unitName != "geshi") {
                throw Failure("TYPE_MISMATCH", "Plugin does not meet unit API or identity contract")
            }
            installed.getValue("unit.geshi")["v3"] = Registration("unit.geshi", { constructor.newInstance() })
            plugins["v3"] = loader
            return mapOf("stable_id" to example.id, "version" to example.version, "installed" to true,
                "sha256" to actual, "implementation_loader" to type.classLoader.javaClass.name,
                "api_loader" to parent.javaClass.name, "child_loader_is_distinct" to true,
                "centimeters" to serializeNumber(example.centimeters), "pid" to ProcessHandle.current().pid())
        } catch (error: Exception) {
            loader.close()
            throw error
        }
    }

    @Synchronized fun forgetV3(): Row {
        if (current.active["unit.geshi"] == "v3") throw Failure("VERSION_CONFLICT", "Plugin version remains active")
        installed.getValue("unit.geshi").remove("v3")
        val weak = plugins.remove("v3")?.let { loader ->
            loader.close()
            WeakReference(loader)
        }
        repeat(4) { if (weak?.get() != null) System.gc() }
        return mapOf("loader_closed" to (weak != null), "loader_weak_reference_cleared" to
            (weak != null && weak.get() == null))
    }

    @Synchronized override fun close() {
        current.retired = true
        if (current.pins == 0) current.registry.close()
        plugins.values.forEach { it.close() }
        installed.getValue("unit.geshi").remove("v3")
        plugins.clear()
    }
}

private class ScaleContract(index: Int) {
    val id = "scale.provider." + index
    val output = "ScaleMeasured" + index % 32
    val input = "ScaleInput" + index % 17
    val entity = "sample-" + index
    val minimum = 1 + index % 29
    val offset = 1 + index % 11
    val dependency = "scale.fact." + index / 3
    fun definition() = Registration(id, { SyntheticProvider(this) })
}

private class SyntheticProvider(private val contract: ScaleContract) : Ability {
    override val id = contract.id
    fun evaluate(input: String, entity: String, value: Int): Row {
        require(input == contract.input && entity == contract.entity && value >= contract.minimum) {
            "Synthetic measurement violates input, entity or minimum contract"
        }
        return mapOf("concept" to contract.output, "entity" to entity, "value" to value + contract.offset,
            "dependency" to contract.dependency)
    }
}

fun scaling(request: Row, factory: RegistryFactory): Row {
    val size = (request["size"] as? Number)?.toInt() ?: throw Failure("TYPE_MISMATCH", "Missing scale size")
    if (size !in setOf(24, 32, 40, 48, 100, 1000, 10000, 50000)) {
        throw Failure("TYPE_MISMATCH", "Unsupported scale size")
    }
    val sections = linkedMapOf<String, Long>()
    fun <T> phase(name: String, action: () -> T): T {
        val start = System.nanoTime()
        val result = action()
        sections[name] = System.nanoTime() - start
        return result
    }
    val runtime = Runtime.getRuntime()
    val memoryBefore = runtime.totalMemory() - runtime.freeMemory()
    val gcBefore = ManagementFactory.getGarbageCollectorMXBeans().sumOf { it.collectionCount.coerceAtLeast(0) }
    val thread = ManagementFactory.getThreadMXBean()
    val cpuBefore = thread.currentThreadCpuTime
    val metadata = mutableListOf<ScaleContract>()
    val byOutput = mutableMapOf<String, MutableList<ScaleContract>>()
    phase("metadata_ns") {
        repeat(size) { index ->
            val contract = ScaleContract(index)
            metadata.add(contract)
            byOutput.getOrPut(contract.output) { mutableListOf() }.add(contract)
        }
    }
    val target = metadata.last()
    val registry = phase("registration_ns") { factory.make(metadata.map { it.definition() }) }
    var replacement: Registry? = null
    val result = try {
        val available = byOutput.getValue(target.output)
        val matching = phase("discovery_ns") {
            available.filter { it.entity == target.entity && it.input == target.input }
        }
        val selected = matching.single()
        check(selected.id == target.id)
        val plan = phase("plan_ns") { listOf(target.dependency, selected.id) }
        val component = phase("instantiation_ns") { registry.get(plan.last()) as SyntheticProvider }
        val answer = phase("execution_ns") { component.evaluate(target.input, target.entity, target.minimum) }
        phase("isolated_update_ns") {
            replacement = factory.make(listOf(target.definition()))
            val newComponent = replacement?.get(target.id) as SyntheticProvider
            check(newComponent !== component)
        }
        mapOf("size" to size, "metadata" to size, "registered" to size,
            "instantiated" to 2, "activated" to 1, "generated" to available.size,
            "selected_provider_ids" to listOf(selected.id), "expansions" to matching.size,
            "answer" to answer, "plan" to plan,
            "heap_before_bytes" to memoryBefore, "heap_sample_peak_bytes" to runtime.totalMemory() - runtime.freeMemory())
    } finally {
        phase("cleanup_ns") {
            replacement?.close()
            registry.close()
            metadata.clear()
            byOutput.clear()
            System.gc()
        }
    }
    val retained = runtime.totalMemory() - runtime.freeMemory()
    val gcAfter = ManagementFactory.getGarbageCollectorMXBeans().sumOf { it.collectionCount.coerceAtLeast(0) }
    val cpuAfter = thread.currentThreadCpuTime
    return result + mapOf("timings" to sections, "retained_heap_bytes" to retained,
        "memory" to mapOf("retained_heap_bytes" to retained), "gc_collections" to gcAfter - gcBefore,
        "threads" to thread.threadCount, "cpu_ns" to if (cpuBefore >= 0L && cpuAfter >= 0L) cpuAfter - cpuBefore else null,
        "scope" to "constraint-bearing instance-specific Kotlin contracts; JVM process heap samples")
}
