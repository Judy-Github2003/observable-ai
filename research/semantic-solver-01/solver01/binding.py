"""Codex, 2026-12-02. Anchor-led domains for the SCVC02 B proposal route."""
from itertools import product

from scvc02.engine import LAYOUTS, Layout

from .constraints import RoleChoice, delayed_bindings


class DelayedBindings:
    """Keep roles as domains until lexical, span and frame constraints propagate."""
    def slot_domains(self, slots, lo, hi):
        if not slots:
            return ({},) if lo == hi else ()
        first, *rest = slots
        tail = tuple(rest)
        if isinstance(first, str):
            end = lo + len(first)
            return self.slot_domains(tail, end, hi) if end <= hi and self.text.startswith(first, lo, hi) else ()
        layouts = []
        cuts = range(lo + 1, hi + 1) if tail else (hi,)
        for cut in cuts:
            if cut <= lo:
                continue
            if not self.tick("layout_span_domain"):
                break
            values = self.nominal(lo, cut)
            if values:
                members = tuple(RoleChoice(value, (lo, cut)) for value in values)
                for remaining in self.slot_domains(tail, cut, hi):
                    layouts.append({first: members, **remaining})
        return tuple(layouts)

    def _solve_roles(self, frame, domains, construction, polarity, anchor):
        explicit = sorted((choices[0].span[0], index) for index, choices in domains.items() if choices[0].span)
        explicit_order = tuple(index for _, index in explicit)
        bounded = max(1, min(128, self.budget - self.used))
        if "role-constraints" in self.engine.disabled:
            accepts = lambda _role, _value: True
        else:
            accepts = lambda role, value: role.accepts(value.graph)
        result = delayed_bindings(frame, domains, scope=(),
                                  order=explicit_order, accepts=accepts, max_nodes=bounded,
                                  max_checks=bounded * 48, max_solutions=bounded,
                                  trace=self.verbose, propagate="type-propagation" not in self.engine.disabled)
        self.csp.update(csp_calls=1, csp_nodes=result.visited_nodes,
                        csp_checks=result.checks, csp_values_pruned=result.pruned_values,
                        csp_unsat=result.status == "UNSAT", csp_truncations=not result.exhaustive)
        if not result.exhaustive:
            self.exhausted = True
        self.note("delayed_binding", frame=frame.key, construction=construction, anchor=anchor,
                  explicit_order=explicit_order, search_status=result.status, operators=polarity,
                  node_visits=result.visited_nodes, checks=result.checks, reasons=result.reasons,
                  csp_steps=result.trace, csp_trace_truncated=result.trace_truncated)
        return result.bindings

    def constraint(self, lo, hi):
        if not self.engine.use_csp:
            yield from super().constraint(lo, hi)
            return
        for start, end, frame in self.frame_anchors(lo, hi):
            arity = len(frame.roles)
            source = tuple(Layout("source-disposal", (0, layout.marker, 1), tail, size)
                           for layout in self.engine.source_layouts if layout.accepts(frame)
                           for size, tail in ((2, ()), (3, (2,)), (3, ("给", 2))))
            this_frame = tuple(spec for spec in (*LAYOUTS, *source)
                               if spec.minimum_roles <= arity <= spec.maximum_roles
                               and not self.engine.disabled.intersection({"grammar", "grammar:" + spec.key}))
            this_frame += ((Layout("active", (), (), 0, 0),) if arity == 0 else ())
            if arity > 1:
                # Overt subject fragments can license a relative or a later share.
                this_frame += (Layout("active", (0,), (), 2),)
            for left, polarity in self.pre(lo, start):
                for right, final, aspect in self.post(end, hi):
                    for spec in this_frame:
                        prefixes = self.slot_domains(spec.before, lo, left)
                        suffixes = self.slot_domains(spec.after, right, final)
                        for head, tail in product(prefixes, suffixes):
                            if self.exhausted:
                                return
                            domains = {**head, **tail}
                            if spec.key in {"ellipsis", "ellipsis-recipient"}:
                                for index, value in self.implicit():
                                    domains[index] = (RoleChoice(value),)
                            for bindings in self._solve_roles(frame, domains, spec.key, polarity, (start, end)):
                                graph = self.finish(frame, bindings, spec.key, aspect, polarity, (start, end))
                                if graph:
                                    yield graph

    def report(self):
        return {**super().report(), "csp": dict(self.csp)}
