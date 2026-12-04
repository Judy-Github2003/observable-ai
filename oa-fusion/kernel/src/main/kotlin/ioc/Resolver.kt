// Codex, 2026-11-30. Explicit goal expansion, data validation and request-local retry.
package ioc

private data class Plan(
    val goal: Goal,
    val method: Method? = null,
    val parts: List<Plan> = emptyList(),
    val known: Result? = null,
    val evidence: String? = null
) {
    val cost: Int = (method?.cost ?: 0) + parts.sumOf { it.cost }
    fun key(): String = if (method == null) "e:" + evidence + ":" + known?.row()
        else method.id + ":" + goal + parts.joinToString(prefix = "(", postfix = ")") { it.key() }
}

class Events(private val requestId: String) {
    val rows = mutableListOf<Row>()
    fun add(stage: String, data: Row = emptyMap()) {
        rows += mapOf("event_id" to "$requestId:" + (rows.size + 1), "stage" to stage) + data
    }
}

data class Solved(val status: String, val result: Row? = null, val selected: List<String> = emptyList(),
                  val steps: List<Row> = emptyList(), val errors: List<String> = emptyList(),
                  val metrics: Row = emptyMap())

class Resolver(private val request: Row, private val snapshot: Snapshot, private val events: Events) {
    private val mode = request.string("strategy", "R3")
    private val strategy = snapshot.registry.get("strategy." + mode.lowercase()) as? SearchStrategy
    private val ceiling = if ("budget" in request) request["budget"].toString().toIntOrNull() ?: -1 else 256
    private val maxDepth = if ("depth" in request) request["depth"].toString().toIntOrNull() ?: -1 else 10
    private val methods = snapshot.registry.ids().filter { it.startsWith("method.") }
        .mapNotNull { snapshot.registry.get(it) as? Method }
    private val byOutput = methods.groupBy { it.output }
    private val facts = request["facts"].items().map { it.row() }
    private val failures = mutableListOf<Failure>()
    private val cache = mutableMapOf<String, Pair<Result, List<Row>>>()
    private var activation = emptySet<Goal>()
    private var generated = 0
    private var rejected = 0
    private var expansions = 0
    private var depthSeen = 0
    private var depthLimited = false
    private var retries = 0
    private var hits = 0
    private var valid = 0
    private var backtracks = 0

    private fun metrics(): Row = mapOf("generated" to generated, "rejected" to rejected,
        "expansions" to expansions, "max_depth" to depthSeen, "retries" to retries,
        "cache_hits" to hits, "valid_plans" to valid, "backtracks" to backtracks,
        "activation_size" to activation.size)
    private fun reject(failure: Failure, goal: Goal, provider: String?, evidence: Any? = null,
                       terminalCandidate: Boolean = true) {
        if (terminalCandidate) failures += failure
        rejected++
        events.add("rejected", mapOf("goal" to goal.row(), "provider_id" to provider,
            "evidence" to evidence, "status" to failure.status, "reason" to failure.message))
    }

    private fun inspectFact(raw: Row, goal: Goal): Plan {
        if (raw.string("entity") != goal.entity) {
            throw Failure("TYPE_MISMATCH", "wrong entity " + raw.string("entity") + " for " + goal.entity)
        }
        val evidence = raw.string("evidence")
        if (evidence.isBlank()) throw Failure("MISSING_DEPENDENCY", "Missing required fact evidence")
        if (raw.string("scope", "WORLD").uppercase() !in setOf("REQUEST", "WORLD")) {
            throw Failure("TYPE_MISMATCH", "Evidence scope is unavailable")
        }
        val time = request["goal"].row()["time"] ?: request["time"]
        if (time != null && raw["time"]?.toString() != time.toString()) {
            throw Failure("TYPE_MISMATCH", "Wrong fact time")
        }
        val concept = snapshot.registry.get("concept." + goal.concept.lowercase()) as? QuantityConcept
            ?: throw Failure("TYPE_MISMATCH", "Unknown quantity concept " + goal.concept)
        if (raw.string("unit") != concept.unit) {
            throw Failure("TYPE_MISMATCH", "Incompatible unit, expected " + concept.unit)
        }
        val value = raw.decimal("value")
        if (!concept.validates(value)) throw Failure("TYPE_MISMATCH", "Quantity violates " + concept.concept)
        return Plan(goal, known = Result(goal, value, concept.unit), evidence = evidence)
    }

    private fun known(goal: Goal, report: Boolean): List<Plan> {
        val matches = facts.filter { it.string("concept") == goal.concept }
        return matches.mapNotNull { raw ->
            try {
                val plan = inspectFact(raw, goal)
                if (report) events.add("evidence", mapOf("goal" to goal.row(), "evidence" to plan.evidence,
                    "value" to plan.known?.row()))
                plan
            } catch (error: Failure) {
                if (report) reject(error, goal, null, raw["evidence"])
                null
            }
        }.distinctBy { it.known?.row() }
    }

    private fun eligible(method: Method, goal: Goal): Boolean =
        try { method.applicable(goal, request) && method.preflight(goal, request) == null }
        catch (_: Failure) { false }

    private fun activate(root: Goal): Set<Goal> {
        val entities = (facts.map { it.string("entity") } + request["entities"].row().keys +
            root.entity + root.others).toSortedSet()
        val targets = (facts.map { Goal(it.string("concept"), it.string("entity")) } +
            entities.flatMap { entity -> methods.map { Goal(it.output, entity) } } + root).distinct()
        val reachable = targets.filterTo(mutableSetOf()) { known(it, false).isNotEmpty() }
        var changed = true
        while (changed) {
            changed = false
            for (goal in targets) {
                if (goal in reachable) continue
                val viable = byOutput[goal.concept].orEmpty().any { method ->
                    eligible(method, goal) && method.requirements(goal).all { it in reachable }
                }
                if (viable) changed = reachable.add(goal) || changed
            }
        }
        events.add("activation", mapOf("reachable" to reachable.map { it.row() }))
        return reachable
    }

    private fun combinations(options: List<List<Plan>>, goal: Goal): List<List<Plan>> {
        var products: List<List<Plan>> = listOf(emptyList())
        for (alternatives in options) {
            val count = products.size.toLong() * alternatives.size
            if (count > ceiling.coerceAtLeast(1)) {
                throw Failure("BUDGET_EXCEEDED", "Candidate plan product exceeds budget for " + goal.concept)
            }
            products = products.flatMap { previous -> alternatives.map { previous + it } }
        }
        return products
    }

    private fun search(goal: Goal, parents: Set<Goal>, remaining: Int, forceMethod: String? = null): List<Plan> {
        depthSeen = maxOf(depthSeen, parents.size)
        if (goal in parents) {
            reject(Failure("NO_VALID_PLAN", "Cyclic goal dependency"), goal, null)
            return emptyList()
        }
        val observed = if (forceMethod == null) known(goal, true) else emptyList()
        if (observed.isNotEmpty()) return observed
        if (remaining == 0) {
            if (mode != "R0") depthLimited = true
            return emptyList()
        }
        val candidates = byOutput[goal.concept].orEmpty()
            .filter { (forceMethod == null || it.id == forceMethod) && it.applicable(goal, request) }
            .sortedWith(compareBy<Method> { it.cost }.thenBy { it.id })
        generated += candidates.size
        val hasReachable = strategy?.activates == true && candidates.any { method ->
            eligible(method, goal) && method.requirements(goal).all { it in activation }
        }
        val plans = mutableListOf<Plan>()
        for (candidate in candidates) {
            events.add("candidate", mapOf("goal" to goal.row(), "provider_id" to candidate.id,
                "version" to candidate.version, "cost" to candidate.cost))
            val preflight = try { candidate.preflight(goal, request) } catch (error: Failure) { error }
            if (preflight != null) {
                val supported = preflight.status != "PRECONDITION_FAILED" ||
                    (runCatching { candidate.requirements(goal) }.getOrDefault(emptyList())
                        .all { known(it, false).isNotEmpty() } &&
                        request["entities"].row()[goal.entity].row().string("shape").isNotBlank())
                reject(preflight, goal, candidate.id, terminalCandidate = supported)
                continue
            }
            val required = candidate.requirements(goal)
            if (hasReachable && required.any { it !in activation }) {
                reject(Failure("NO_VALID_PLAN", "Inputs are unreachable under current evidence"), goal,
                    candidate.id)
                continue
            }
            if (expansions >= ceiling) throw Failure("BUDGET_EXCEEDED", "Candidate expansion budget exhausted")
            expansions++
            val options = required.map { search(it, parents + goal, remaining - 1) }
            if (options.any { it.isEmpty() }) {
                backtracks++
                reject(Failure("NO_VALID_PLAN", "Unsatisfied provider inputs"), goal, candidate.id)
                continue
            }
            productsAppend(plans, candidate, goal, combinations(options, goal))
        }
        return plans
    }

    private fun productsAppend(plans: MutableList<Plan>, method: Method, goal: Goal,
                               options: List<List<Plan>>) {
        for (parts in options) plans += Plan(goal, method, parts)
    }

    private fun compute(plan: Plan): Pair<Result, List<Row>> {
        val key = plan.key()
        if (strategy?.retries == true) {
            cache[key]?.let {
                hits++
                events.add("cache_hit", mapOf("goal" to plan.goal.row(), "provider_id" to plan.method?.id,
                    "evidence" to plan.evidence))
                return it
            }
        }
        val result = if (plan.method == null) {
            Pair(requireNotNull(plan.known), emptyList())
        } else {
            val dependencies = plan.parts.map { compute(it) }
            val inputs = dependencies.map { it.first }
            val value = try {
                plan.method.invoke(plan.goal, inputs)
            } catch (error: Failure) {
                events.add("execution_failure", mapOf("goal" to plan.goal.row(), "provider_id" to plan.method.id,
                    "status" to error.status, "reason" to error.message))
                throw error
            }
            val step = mapOf("provider_id" to plan.method.id, "version" to plan.method.version,
                "goal" to plan.goal.row(), "inputs" to inputs.map { it.row() }, "result" to value.row())
            events.add("method_result", step)
            Pair(value, dependencies.flatMap { it.second } + step)
        }
        if (strategy?.retries == true) cache[key] = result
        return result
    }

    fun run(goal: Goal, only: String? = null): Solved {
        if (strategy == null || ceiling !in 0..100000 || maxDepth !in 0..40 ||
            goal.concept.isBlank() || goal.entity.isBlank()) {
            return Solved("TYPE_MISMATCH", errors = listOf("Invalid strategy or goal"))
        }
        if ("permissions" in request && "read" !in request["permissions"].items()) {
            return Solved("PERMISSION_DENIED", errors = listOf("Read permission is required"))
        }
        return try {
            if (strategy.activates) activation = activate(goal)
            var initial = emptyList<Plan>()
            for (layer in strategy.layers(maxDepth)) {
                initial = search(goal, emptySet(), layer, only)
                if (initial.isNotEmpty()) break
            }
            val choices = initial.filter { only == null || it.method?.id == only }.distinctBy { it.key() }
                .sortedWith(compareBy<Plan> { it.cost }.thenBy { it.key() })
            valid = choices.size
            val successes = mutableListOf<Pair<Result, List<Row>>>()
            var winningCost: Int? = null
            var lastError: Failure? = null
            for (plan in choices) {
                if (winningCost != null && plan.cost > winningCost) break
                if (lastError != null) {
                    if (!strategy.retries) break
                    retries++
                    events.add("retry", mapOf("reason" to lastError.message, "alternative" to plan.method?.id,
                        "verified_subresults" to cache.size))
                }
                try {
                    successes += compute(plan)
                    winningCost = plan.cost
                    lastError = null
                    if (successes.size > 1) break
                } catch (error: Failure) {
                    lastError = error
                }
            }
            when {
                successes.size > 1 -> Solved("AMBIGUOUS", steps = successes.flatMap { it.second },
                    errors = listOf("Multiple equally ranked successful plans"), metrics = metrics())
                successes.size == 1 -> {
                    val (value, steps) = successes.single()
                    Solved("SUCCESS", value.row(), steps.map { it.string("provider_id") }.distinct(), steps,
                        metrics = metrics())
                }
                lastError != null -> Solved(lastError.status, errors = listOf(lastError.message.orEmpty()), metrics = metrics())
                else -> {
                    val hard = listOf("PERMISSION_DENIED", "TYPE_MISMATCH", "PRECONDITION_FAILED")
                        .firstNotNullOfOrNull { status -> failures.firstOrNull { it.status == status } }
                    val status = if (depthLimited && failures.isEmpty()) "BUDGET_EXCEEDED" else hard?.status
                        ?: if (goal.concept !in byOutput && facts.none { it.string("concept") == goal.concept })
                            "UNKNOWN" else "NO_VALID_PLAN"
                    Solved(status, errors = listOf(hard?.message ?: "No goal plan from current evidence"), metrics = metrics())
                }
            }
        } catch (error: Failure) {
            events.add("failed", mapOf("status" to error.status, "reason" to error.message))
            Solved(error.status, errors = listOf(error.message.orEmpty()), metrics = metrics())
        }
    }
}
