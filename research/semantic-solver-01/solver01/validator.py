"""Codex, 2026-12-02. Independent graph and evidence verification for SCVC02."""
from dataclasses import asdict, dataclass

from scvc02.composition import UNARY_CONTRACTS
from scvc02.scope import CONTRACTS
from scvc02.teacher import is_a


PROPOSITION = frozenset({"event", "operator"})
NOMINAL = frozenset({"entity", "variable"})
QUERY = {"谁": "person", "哪里": "location", "哪儿": "location",
         "什么": "entity", "多少": "entity"}
UNARY_EVIDENCE = {}
for contract in UNARY_CONTRACTS:
    for operation in contract.chain:
        UNARY_EVIDENCE.setdefault(operation, set()).add(contract.identity)
BINARY_EVIDENCE = {}
for contract in CONTRACTS:
    BINARY_EVIDENCE.setdefault(contract.operator, set()).add(contract.identity)
UNARY = frozenset(UNARY_EVIDENCE) | {
    "question", "imperative", "quote", "correction", "hypothesis",
}
QUANTIFIERS = frozenset({"forall", "exists"})
UNARY_SURFACE_EVIDENCE = {
    "quote": {"T:quote"},
    "correction": {"T:explicit-correction", "T:prefix:correction"},
    "reported": {"T:reported-content", "T:prefix:reported"},
    "question": {"T:question-variable", "T:clause-question"},
    "imperative": {"T:prefix:imperative"},
}


@dataclass(frozen=True, slots=True)
class Issue:
    code: str
    path: tuple
    detail: str = ""
    blocking: bool = True


@dataclass(frozen=True, slots=True)
class ProofStep:
    path: tuple
    contract: str
    premises: tuple
    evidence: tuple
    evidence_scope: str


@dataclass(frozen=True, slots=True)
class Validation:
    valid: bool
    complete: bool
    issues: tuple[Issue, ...]
    proof: tuple[ProofStep, ...]

    def as_dict(self):
        return asdict(self)


@dataclass(frozen=True, slots=True)
class _Binder:
    identity: str
    role: str
    domain_type: str


def _known_type(node):
    kind = node.get("kind")
    if kind == "event":
        return "event"
    if kind == "operator":
        return "proposition"
    return node.get("type")


def _type_meets(actual, allowed):
    if not isinstance(actual, str) or actual in {"", "unknown", "any"}:
        return False
    return not allowed or any(is_a(actual, expected) for expected in allowed)


def _proposition_slot(value, nominal_type, allowed):
    # A wh variable is a restricted domain for the missing value. The role
    # itself narrows a generic question while an ordinary entity cannot.
    if value.get("kind") == "variable" and not value.get("quantified"):
        if value.get("name") == "什么" and any(x in {"proposition", "event"} for x in allowed):
            return True
        return _type_meets(nominal_type, allowed) or (
            nominal_type == "entity" and value.get("name") in {"什么", "多少"}
            and any(is_a(expected, "entity") for expected in allowed))
    return _type_meets(nominal_type, allowed)


class GraphValidator:
    """Check graphs without calling SCVC02's parser, scoring or role matcher."""

    def __init__(self, frame_contract, *, depth_limit=96, node_limit=8192):
        self.frame_contract = frame_contract
        self.depth_limit = depth_limit
        self.node_limit = node_limit

    def validate(self, graph, evidence=(), *, text=None, construction=None, witnesses=None):
        """Use parser-owned refs without inventing their character locations.

        A node-local witness has keys `refs` and optionally `span` and `surface`.
        The remaining R03 evidence is pooled over the whole candidate. In the
        proof this is explicitly marked candidate-wide, never span alignment.
        """
        context = _ValidationRun(self, evidence, text, construction, witnesses)
        context.walk(graph, (), (), False, frozenset())
        if not context.evidence:
            context.issue("MISSING_GRAPH_EVIDENCE", ())
        if isinstance(graph, dict) and graph.get("kind") in ("entity", "variable"):
            context.issue("FRAGMENT_ROOT", (), blocking=False)
        valid = not any(issue.blocking for issue in context.issues)
        return Validation(valid, valid and not context.issues, tuple(context.issues),
                          tuple(context.proof))


class _ValidationRun:
    def __init__(self, validator, evidence, text, construction, witnesses):
        self.validator = validator
        self.text = text
        self.construction = construction
        self.issues = []
        self.proof = []
        self.seen = 0
        self.used = set()
        self.evidence = self.evidence_refs(evidence, ())
        self.witnesses = witnesses or {}

    def issue(self, code, path, detail="", *, blocking=True):
        self.issues.append(Issue(code, path, detail, blocking))

    def evidence_refs(self, refs, path):
        if not isinstance(refs, (tuple, list, set, frozenset)) or any(
                not isinstance(ref, str) or not ref or not ref.startswith(("OA:", "T:"))
                for ref in refs):
            self.issue("MALFORMED_EVIDENCE_REFERENCE", path)
            return frozenset()
        return frozenset(refs)

    def prove(self, path, contract, refs, premises=()):
        """Record the independently checked inference in child-before-parent order."""
        matched = self.evidence.intersection(refs)
        basis = "candidate-wide" if matched else "structural"
        witness = self.witnesses.get(path)
        if witness is not None and not isinstance(witness, dict):
            self.issue("MALFORMED_LOCAL_WITNESS", path)
        elif witness is not None:
            local = self.evidence_refs(witness.get("refs", ()), path)
            if not local or not local <= self.evidence:
                self.issue("UNREGISTERED_LOCAL_EVIDENCE", path)
            else:
                # Local alignment is a stronger receipt, so validate it against the
                # original normalization coordinate system supplied by the caller.
                span = witness.get("span")
                if span is None:
                    basis = "node-local"
                elif (isinstance(span, (tuple, list)) and len(span) == 2
                      and all(type(pos) is int for pos in span) and self.text is not None
                      and 0 <= span[0] < span[1] <= len(self.text)
                      and witness.get("surface") == self.text[span[0]:span[1]]):
                    basis = "node-local-span"
                else:
                    self.issue("INVALID_EVIDENCE_SPAN", path)
                matched |= local
        self.proof.append(ProofStep(path, contract, tuple(premises), tuple(sorted(matched)), basis))

    def walk(self, node, path, binders, question, ancestors):
        self.seen += 1
        if self.seen > self.validator.node_limit or len(path) > self.validator.depth_limit:
            if not self.issues or self.issues[-1].code != "VALIDATION_BUDGET":
                self.issue("VALIDATION_BUDGET", path, blocking=False)
            return
        if not isinstance(node, dict):
            self.issue("MALFORMED_NODE", path)
            return
        if id(node) in ancestors:
            self.issue("SCOPE_CYCLE", path)
            return
        ancestors = ancestors | {id(node)}
        kind = node.get("kind")
        if kind == "event":
            self.event(node, path, binders, question, ancestors)
        elif kind == "operator":
            self.operator(node, path, binders, question, ancestors)
        elif kind == "entity":
            self.entity(node, path, binders, question, ancestors)
        elif kind == "variable":
            self.variable(node, path, binders, question)
        elif kind == "document":
            self.document(node, path, ancestors)
        else:
            self.issue("UNREGISTERED_NODE_KIND", path, str(kind))

    def event(self, node, path, binders, question, ancestors, relative_slot=None):
        predicate = node.get("predicate")
        frame = self.validator.frame_contract(predicate) if isinstance(predicate, str) else None
        if frame is None:
            self.issue("UNKNOWN_FRAME", path, str(predicate))
            return
        refs = frozenset(frame.evidence)
        if not refs or not refs & self.evidence:
            self.issue("MISSING_FRAME_EVIDENCE", path, frame.key)
        if frame.evidence and frame.evidence[0].startswith(("OA:SCVC02:MAP:", "OA:SS01:MAP:")):
            if frame.evidence[0] not in self.evidence or not refs.intersection(frame.evidence[1:]) & self.evidence:
                self.issue("MISSING_NATIVE_FRAME_WITNESS", path, frame.key)
        roles = node.get("roles")
        if not isinstance(roles, dict):
            self.issue("MALFORMED_ROLE_RECORD", path)
            return
        reachable = []
        spec = {role.name: role for role in frame.roles}
        for name, value in sorted(roles.items(), key=lambda item: str(item[0])):
            slot_path = (*path, "roles", name)
            role = spec.get(name)
            if role is None:
                self.issue("UNDECLARED_ROLE", slot_path)
            if not isinstance(value, dict):
                self.issue("MALFORMED_ROLE_VALUE", slot_path)
                continue
            reachable.append(slot_path)
            actual = _known_type(value)
            if role and not _proposition_slot(value, actual, role.types):
                self.issue("ROLE_TYPE_MISMATCH", slot_path, str(actual) + " ∉ " + repr(role.types))
            self.walk(value, slot_path, binders, question, ancestors)
            if value.get("kind") == "variable" and value.get("quantified"):
                identity = value.get("variable_id")
                binder = next((item for item in reversed(binders) if item.identity == identity), None)
                if binder and binder.role == name:
                    self.used.add(binder)
        if relative_slot is not None and relative_slot[0] not in spec:
            self.issue("UNDECLARED_RELATIVE_ROLE", path, relative_slot[0])
        missing = set()
        for role in frame.roles:
            if role.name in roles:
                if relative_slot and role.name == relative_slot[0]:
                    self.issue("RELATIVE_ROLE_OCCUPIED", path, role.name)
                continue
            if relative_slot and role.name == relative_slot[0]:
                if not _type_meets(relative_slot[1], role.types):
                    self.issue("RELATIVE_HEAD_TYPE_MISMATCH", path, role.name)
            elif not role.optional:
                missing.add(role.name)
                self.issue("MISSING_REQUIRED_ROLE", (*path, "roles", role.name), blocking=False)
        declared = node.get("missing_roles", ())
        if not isinstance(declared, (tuple, list)) or any(
                not isinstance(role, str) or role not in spec or role in roles for role in declared):
            self.issue("INCONSISTENT_OPEN_SLOTS", path)
        elif set(declared) - missing - ({relative_slot[0]} if relative_slot else set()):
            self.issue("UNRESOLVED_OPEN_SLOTS", path, blocking=False)
        self.source_attachment(frame, roles, path)
        self.prove(path, "FRAME:" + frame.key, refs, reachable)

    def source_attachment(self, frame, roles, path):
        """Treat a bare string split as an unproven optional Source host.

        The inherited generic SVO layout permits both objects to come from
        neighboring characters without a source construction. Contiguity
        alone supplies no independent syntactic evidence of separation.
        """
        if not self.text or not any(role.name == "source" and role.optional for role in frame.roles):
            return
        values = (roles.get("source"), roles.get("theme"))
        if any(not isinstance(value, dict) or value.get("kind") != "entity"
               or not isinstance(value.get("name"), str) or not value["name"]
               or value.get("modifiers") or value.get("determiner") or value.get("quantity")
               for value in values):
            return
        source, theme = (value["name"] for value in values)
        # Do not infer a match when a verb form and adjacent source/theme pair
        # occur in more than one possible context within the sentence.
        offsets = set()
        for form in frame.forms:
            for order in (source + theme, theme + source):
                for aspect in ("", "了", "过", "着"):
                    phrase = form + aspect + order
                    begin = self.text.find(phrase)
                    while begin >= 0:
                        offsets.add((begin, begin + len(phrase)))
                        begin = self.text.find(phrase, begin + 1)
        if len(offsets) == 1:
            start, stop = next(iter(offsets))
            self.issue("UNLICENSED_BARE_SOURCE_SPLIT", (*path, "roles", "source"),
                       f"{start}:{stop}", blocking=False)

    def operator(self, node, path, binders, question, ancestors):
        operation = node.get("operator")
        args = node.get("args")
        if not isinstance(operation, str) or not isinstance(args, (list, tuple)):
            self.issue("MALFORMED_OPERATOR", path)
            return
        shapes = self.operator_shape(operation)
        if not shapes:
            self.issue("UNKNOWN_OPERATOR", path, operation)
            return
        shape = shapes.get(len(args))
        if shape is None:
            self.issue("OPERATOR_ARITY", path, operation + ":" + str(len(args)))
            return
        refs = (BINARY_EVIDENCE.get(operation, set()) | UNARY_EVIDENCE.get(operation, set())
                | UNARY_SURFACE_EVIDENCE.get(operation, set())
                | {"T:scope:" + operation, "T:unary-scope:" + operation,
                   "OA:SS01:SCOPE:" + operation})
        if operation in QUANTIFIERS:
            refs.add("T:typed-quantifier")
        surface_signal = not path and self.text and (
            operation == "question" and self.text.rstrip("。！!").endswith(("？", "?", "吗", "么"))
            or operation == "imperative" and self.text.startswith("请"))
        if not refs & self.evidence and not surface_signal:
            self.issue("MISSING_OPERATOR_EVIDENCE", path, operation)
        binder = self.binder(node, path, args, binders) if operation in QUANTIFIERS else None
        children = []
        for index, (child, accepted) in enumerate(zip(args, shape)):
            child_path = (*path, "args", index)
            if (not isinstance(child, dict) or not isinstance(child.get("kind"), str)
                    or child["kind"] not in accepted):
                if (isinstance(child, dict) and child.get("kind") == "entity"
                        and accepted == PROPOSITION):
                    self.issue("OPEN_PROPOSITION_OPERAND", child_path, blocking=False)
                else:
                    self.issue("OPERATOR_OPERAND_TYPE", child_path, str(accepted))
            if (operation == "reported" and len(args) == 2 and index == 0 and isinstance(child, dict)
                    and not _type_meets(_known_type(child), ("social",))):
                self.issue("REPORT_SPEAKER_TYPE", child_path)
            next_binders = binders
            if operation in {"quote", "reported", "question"}:
                # Outer quantification may not capture a variable in a different
                # report or quotation. In a query, existing lexical binders persist.
                next_binders = () if operation in {"quote", "reported"} else binders
            if binder and index == 1:
                next_binders = (*binders, binder)
            self.walk(child, child_path, next_binders,
                      operation == "question" or question and operation not in {"quote", "reported"}, ancestors)
            children.append(child_path)
        if binder and binder not in self.used:
            self.issue("QUANTIFIER_ROLE_NOT_BOUND", path, binder.identity + ":" + binder.role)
        if surface_signal:
            # The receipt is synthetic and documented as input punctuation, never
            # reported as a matching candidate witness.
            self.proof.append(ProofStep((*path, "input_marker"), "QUESTION_OR_IMPERATIVE_MARKER",
                                        (), (), "normalized-input"))
            children.append((*path, "input_marker"))
        self.prove(path, "OPERATOR:" + operation, refs, children)

    @staticmethod
    def operator_shape(operation):
        if operation == "reported":
            return {1: (PROPOSITION,), 2: (NOMINAL, PROPOSITION)}
        if operation in QUANTIFIERS:
            return {2: (frozenset({"entity"}), PROPOSITION)}
        if operation in BINARY_EVIDENCE:
            return {2: (PROPOSITION, PROPOSITION)}
        if operation in UNARY:
            return {1: (PROPOSITION,)}
        return {}

    def binder(self, node, path, args, binders):
        raw = node.get("binder")
        identifier = raw.get("variable_id") if isinstance(raw, dict) else None
        target = raw.get("role") if isinstance(raw, dict) else None
        domain_type = args[0].get("type") if isinstance(args[0], dict) else None
        if any(not isinstance(value, str) or not value for value in (identifier, target, domain_type)):
            self.issue("MALFORMED_BINDER", path)
            return None
        if any(item.identity == identifier for item in binders):
            self.issue("DUPLICATE_BINDER_ID", path, identifier)
            return None
        return _Binder(identifier, target, domain_type)

    def variable(self, node, path, binders, question):
        identity, actual = node.get("variable_id"), node.get("type")
        if not _type_meets(actual, ()):
            self.issue("UNSUPPORTED_VARIABLE_TYPE", path, str(actual))
        if node.get("quantified"):
            bound = next((item for item in reversed(binders) if item.identity == identity), None)
            if bound is None:
                self.issue("DANGLING_VARIABLE", path, str(identity))
            elif not _type_meets(actual, (bound.domain_type,)):
                self.issue("QUANTIFIER_DOMAIN_TYPE", path, str(actual) + " ∉ " + bound.domain_type)
        elif (not question or not isinstance(node.get("name"), str)
              or node["name"] not in QUERY):
            self.issue("UNSCOPED_QUERY_VARIABLE", path)
        elif path and not _type_meets(actual, (QUERY[node["name"]],)):
            self.issue("QUERY_VARIABLE_TYPE_MISMATCH", path, str(actual))
        self.prove(path, "QUANTIFIED_VARIABLE" if node.get("quantified") else "QUERY_VARIABLE",
                   {"T:typed-quantifier"} if node.get("quantified") else {"T:question-variable"})

    def entity(self, node, path, binders, question, ancestors):
        declared = node.get("type")
        name = node.get("name")
        if not isinstance(name, str) or not name.strip() or not _type_meets(declared, ()):
            self.issue("UNSUPPORTED_ENTITY", path)
        sense = node.get("sense")
        refs = set()
        if isinstance(sense, str):
            refs.add(sense)
            if sense not in self.evidence:
                self.issue("MISSING_LEXICAL_SENSE_EVIDENCE", path, sense)
        if isinstance(name, str):
            # Teacher leaves do not carry `sense` in R03. Bind only exact lexical IDs
            # here; clustered aliases and morphology remain pooled evidence.
            refs.update((f"OA:SCV2:LEX:{name}", f"OA:SCV2:TEACHER:LEX:{name}"))
        quantity = node.get("quantity")
        if quantity is not None and (type(quantity) is not int or quantity < 0):
            self.issue("INVALID_QUANTITY", path)
        modifiers = node.get("modifiers", ())
        if not isinstance(modifiers, (list, tuple)) or any(not isinstance(x, str) or not x for x in modifiers):
            self.issue("INVALID_MODIFIERS", path)
        premises = []
        for relation in ("owner", "attributed_to"):
            if relation in node:
                child_path = (*path, relation)
                child = node[relation]
                if not isinstance(child, dict) or child.get("kind") != "entity":
                    self.issue("INVALID_NOMINAL_RELATION", child_path)
                self.walk(child, child_path, binders, question, ancestors)
                premises.append(child_path)
        if relative := node.get("relative"):
            relative_path = (*path, "relative")
            self.relative(relative, relative_path, declared, binders, question, ancestors)
            premises.append(relative_path)
            refs.add("T:relative")
        self.prove(path, "ENTITY_DESCRIPTION", refs, premises)

    def relative(self, relative, path, head_type, binders, question, ancestors):
        """Verify the licensed gap while preserving its optional scope wrapper."""
        if not isinstance(relative, dict) or not isinstance(relative.get("head_role"), str):
            self.issue("MALFORMED_RELATIVE", path)
            return
        if "T:relative" not in self.evidence:
            self.issue("MISSING_RELATIVE_EVIDENCE", path)
        slot = relative["head_role"]
        predicate = relative.get("predicate")
        node = relative.get("scoped_body")
        if node is None:
            node = {"kind": "event", "predicate": predicate, "roles": relative.get("roles")}
        elif not isinstance(node, dict):
            self.issue("MALFORMED_RELATIVE_BODY", path)
            return
        parent_paths = []
        seen = set(ancestors)
        current = path
        while node.get("kind") == "operator":
            if id(node) in seen:
                self.issue("SCOPE_CYCLE", current)
                return
            seen.add(id(node))
            operation, args = node.get("operator"), node.get("args", ())
            if (not isinstance(operation, str) or operation not in UNARY_EVIDENCE or not isinstance(args, (list, tuple))
                    or len(args) != 1 or not isinstance(args[0], dict)):
                self.issue("INVALID_RELATIVE_SCOPE", current)
                return
            refs = UNARY_EVIDENCE[operation] | {"T:unary-scope:" + operation}
            if not refs & self.evidence:
                self.issue("MISSING_OPERATOR_EVIDENCE", current, operation)
            child = (*current, "args", 0)
            parent_paths.append((current, operation, refs, child))
            current, node = child, args[0]
        if id(node) in seen:
            self.issue("SCOPE_CYCLE", current)
            return
        if node.get("kind") != "event" or node.get("predicate") != predicate:
            self.issue("RELATIVE_FRAME_MISMATCH", current)
            return
        self.event(node, current, binders, question, frozenset(seen | {id(node)}), (slot, head_type))
        for output, operation, refs, child in reversed(parent_paths):
            self.prove(output, "RELATIVE_SCOPE:" + operation, refs, (child,))

    def document(self, node, path, ancestors):
        segments = node.get("segments")
        if not isinstance(segments, list) or len(segments) < 2:
            self.issue("MALFORMED_DOCUMENT", path)
            return
        previous_end = 0
        premises = []
        for index, segment in enumerate(segments):
            child_path = (*path, "segments", index)
            if not isinstance(segment, dict):
                self.issue("MALFORMED_DOCUMENT_SEGMENT", child_path)
                continue
            span = segment.get("normalized_span")
            if (not isinstance(span, (tuple, list)) or len(span) != 2
                    or not all(type(x) is int for x in span) or not previous_end <= span[0] < span[1]
                    or self.text is not None and span[1] > len(self.text)):
                self.issue("INVALID_DOCUMENT_SPAN", child_path)
            else:
                previous_end = span[1]
            if segment.get("graph") is None:
                self.issue("OPEN_DOCUMENT_SEGMENT", child_path, blocking=False)
            else:
                premises.append((*child_path, "graph"))
                self.walk(segment["graph"], (*child_path, "graph"), (), False, ancestors)
        self.prove(path, "DOCUMENT_SEGMENTS", (), premises)
