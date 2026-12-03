"""Codex, 2026-12-03. Scoped valency evidence separate from lexical category and execution."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from unicodedata import normalize

from sse.grammar_rules import FRAMES as REVIEWED_FRAMES
from stcn.grammar import MARKER


VERSION = "sse02.valency.train.v1"
MODES = frozenset({"legacy", "explore", "ud", "open", "compose"})
_RESULT_MORPHEMES = {"完": "event_completion"}
_CLOSED_MARKERS = frozenset({"DE", "DE_ADV", "BA", "BEI", "PREP", "ASP", "NEG", "AUX", "JOIN",
                             "IF", "THEN", "Q", "QWORD", "CLF", "DET"})
_CLOSED_FORMS = frozenset(form for form, tags in MARKER.items() if _CLOSED_MARKERS.intersection(tags)) | {
    "是", "就是", "不是", "有", "没有", "在", "为", "以", "令", "让", "欲",
}
ROLE_SCHEMAS = {
    "intransitive": (), "transitive": ("object",), "transfer": ("recipient", "object"),
    "locative": ("location",), "placement": ("object", "location"),
    "existential": ("object",), "possessive": ("object",), "copula": ("object",),
    "report": ("content",), "report-recipient": ("recipient", "content"),
    "inquiry": ("recipient", "content"), "clausal-complement": ("content",),
}


def form_key(form):
    return normalize("NFC", form)


@dataclass(frozen=True, slots=True)
class Frame:
    family: str
    required: tuple
    source: str
    authority: str
    evidence: tuple
    optional: tuple = ()
    construction: str = ""
    confidence: str = "reviewed"
    contrasts: tuple = ()
    sense_binding: str = "surface/VERB"
    composition: tuple = ()

    @property
    def proves_missing_slot(self):
        return self.authority in {"SSE01_REVIEWED", "TEACHER_REVIEW"}


_REVIEWED = {
    form: tuple(Frame(f.family, f.required, f.source, "SSE01_REVIEWED",
                      (f"sse01:reviewed:{form}:{f.family}",),
                      construction=f.family, contrasts=("Do not manufacture an unexpressed required slot.",))
                for f in frames)
    for form, frames in REVIEWED_FRAMES.items()
}


class ValencyProvider:
    """Read a frozen sidecar. A request never mutates its permissions."""

    def __init__(self, sidecar=None, *, mode="open", _payload=None, _teacher=None):
        if mode not in MODES:
            raise ValueError("unknown valency mode")
        if sidecar is not None and _payload is not None:
            raise ValueError("choose a sidecar or an already loaded payload")
        self.mode = mode
        self.teacher = dict(_teacher or {})
        if sidecar is not None:
            path = Path(sidecar)
            self.payload = json.loads(path.read_bytes())
            if self.payload.get("version") != VERSION:
                raise ValueError("valency sidecar version mismatch")
        else:
            self.payload = _payload or {"version": VERSION, "entries": {}}

    def with_review(self, overrides, *, source="independent-diagnostic-review"):
        """Construct an isolated FDA intervention by surface and reviewed family."""
        reviewed = {}
        for surface, families in overrides.items():
            if isinstance(families, str):
                families = [families]
            if not families:
                raise ValueError("V override must review an allowed family")
            key = form_key(surface)
            frames = []
            for family in families:
                if family not in ROLE_SCHEMAS:
                    raise ValueError("unknown reviewed construction family")
                frames.append(Frame(family, ROLE_SCHEMAS[family], source, "TEACHER_REVIEW",
                                    (f"{source}:{key}:{family}",), construction=family))
            reviewed[key] = tuple(frames)
        return ValencyProvider(mode=self.mode, _payload=self.payload, _teacher=self.teacher | reviewed)

    def lookup(self, surface):
        form = form_key(surface)
        direct = self._direct(form)
        if (self.mode != "compose" or direct or form in _CLOSED_FORMS
                or len(form) < 2 or form[-1] not in _RESULT_MORPHEMES):
            return direct
        stem, result = form[:-1], form[-1]
        controlling = next((frame for frame in self._direct(stem)
                            if frame.family == "transitive" and frame.required == ("object",)), None)
        if controlling is None:
            return direct
        return (Frame("transitive", ("object",), controlling.source, "TYPED_RESULTATIVE",
                      (*controlling.evidence, "sse02:result-morpheme:"+result),
                      construction="inherited-V-RESULT-completion", confidence="structural_transfer",
                      contrasts=("The fused spelling must have real independent VERB evidence.",
                                 "The result applies to the overt object's governing event."),
                      composition=(stem, result, _RESULT_MORPHEMES[result])),)

    def _direct(self, form):
        if form in self.teacher:
            return self.teacher[form]
        reviewed = _REVIEWED.get(form, ())
        if self.mode in {"legacy", "explore"}:
            return reviewed
        entry = self.payload["entries"].get(form, {})
        learned = []
        for row in entry.get("licensed", ()):
            if self.mode == "ud" and row["authority"] != "UD_REPEATED_CONSTRUCTION":
                continue
            if form in _CLOSED_FORMS and not (
                    not reviewed and {"PREP", "V"} <= set(MARKER.get(form, ()))
                    and row["family"] == "transitive"):
                # Genuine coverbs can retain a separately attested stand-alone
                # object frame. A noisy ccomp on a coverb does not create a
                # proposition-introducing license.
                continue
            # An attested corpus shape can add a legitimate construction to a
            # known spelling. A reviewed frame already owns its same-family route.
            if any(f.family == row["family"] for f in reviewed):
                continue
            learned.append(Frame(row["family"], tuple(row["required"]), row["source"], row["authority"],
                                 tuple(row["evidence"]), tuple(row["optional"]), row["construction"],
                                 row["confidence"], tuple(row["contrasts"])))
        return (*reviewed, *learned)

    def explain(self, surface):
        form = form_key(surface)
        entry = self.payload["entries"].get(form, {})
        effective = self.lookup(form)
        return {"surface": surface, "normalized_form": form,
                "mode": self.mode, "inherited_reviews": len(_REVIEWED.get(form, ())),
                "closed_class_policy_block": form in _CLOSED_FORMS and any(
                    row["family"] not in {frame.family for frame in effective}
                    for row in entry.get("licensed", ())),
                "observations": entry.get("counts", {}),
                "observed_groups": entry.get("distinct_subjects", {}),
                "licensed": [asdict(frame) for frame in effective],
                "evidence_hint": entry.get("native_contract_count", 0),
                "status": ("LICENSED" if effective else "OBSERVED_NOT_LICENSED" if entry else "NO_SOURCE_RECORD")}
