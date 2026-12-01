"""Release authorized research ELUs against a closed Class/Grammar/Def set.

Codex, 2026-12-01. Corpus proposals form a separate catalogue; release takes IDs
of already implemented and reviewed research rules. It never executes data.
"""

from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import sys

from .runtime_rules import entries

GE03_CHART_SHA256 = "247f71c0d62ed4448ce84d46065d0a32e9ebbead0b5222e6a866138eaa800939"
EM01_MEMORY_SHA256 = "8a29f54ab3539ecc3c175cfad122f0e6316e16bbb01655e129001e00714d0c16"


def canonical_sha(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_sha(path):
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


@lru_cache(maxsize=4)
def load_native(path, expected_sha, module_name):
    path = Path(path)
    source = path.read_bytes()
    if sha256(source.replace(b"\r\n", b"\n")).hexdigest() != expected_sha:
        raise ValueError(f"Unexpected digest for frozen {path.name}")

    class PinnedSourceLoader(SourceFileLoader):
        def get_code(self, fullname):
            return self.source_to_code(source, self.path)

    spec = spec_from_file_location(module_name, path, loader=PinnedSourceLoader(module_name, str(path)))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load frozen {path.name}")
    module = module_from_spec(spec)
    sys.modules[module_name] = module  # Native dataclasses resolve their owning module.
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def chart_module(native_root):
    return load_native(Path(native_root).resolve() / "chart.py", GE03_CHART_SHA256, "_oa_sf01_ge03_chart")


def native_grants(selected, em01_root, fingerprints):
    memory = load_native(Path(em01_root).resolve() / "memory.py", EM01_MEMORY_SHA256, "_oa_sf01_em01_memory")

    def elu(entry):
        class GrammarELU(memory.Asset):
            ID = entry["grammar_id"]
            KIND = "research-grammar-elu"
            SOURCES = tuple(entry["evidence_ids"])

            @classmethod
            def fingerprint(cls):
                return canonical_sha({"entry": entry, "implementation": fingerprints})

            @classmethod
            def grant(cls, context):
                context.record("research_activation", grammar_id=cls.ID, effects=["READ_ONLY"])
                return cls.ID

        return GrammarELU

    installed = {(entry["grammar_id"], 1): elu(entry) for entry in selected}
    active = memory.Release.compile(memory.Manifest.of(installed), installed, fingerprints)
    invocation = memory.Invocation(active)
    granted = [invocation.call(entry["grammar_id"], "grant") for entry in selected]
    if granted != [entry["grammar_id"] for entry in selected]:
        raise ValueError("ELU activation result does not match reviewed grammar")
    return {"engine": "EM01 Manifest/Release/Invocation", "identity": active.identity, "trace": invocation.trace}


class InjectionRelease:
    """Immutable rule cohort, with reversible versions and read-only authority."""

    __slots__ = ("_serialized_entries", "_serialized_receipt", "_em01_root")

    def __init__(self, selected, receipt, em01_root):
        self._serialized_entries = json.dumps(selected, sort_keys=True, ensure_ascii=False)
        self._serialized_receipt = json.dumps(receipt, sort_keys=True, ensure_ascii=False)
        self._em01_root = em01_root

    @property
    def rules(self):
        return tuple(json.loads(self._serialized_entries))

    @property
    def receipt(self):
        return json.loads(self._serialized_receipt)

    @classmethod
    def compile(cls, rule_ids=None, em01_root=None):
        index = {entry["grammar_id"]: entry for entry in entries()}
        ids = tuple(index) if rule_ids is None else tuple(rule_ids)
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate Grammar identity in release")
        unknown = set(ids) - index.keys()
        if unknown:
            raise ValueError(f"Unreviewed Grammar cannot become executable: {sorted(unknown)}")
        selected = [deepcopy(index[key]) for key in sorted(ids)]
        here = Path(__file__).resolve().parent
        fingerprints = {name: file_sha(here / name) for name in (
            "inject.py", "runtime.py", "runtime_lexicon.py", "runtime_rules.py", "runtime_semantics.py"
        )}
        fingerprints["frozen GE03 chart"] = GE03_CHART_SHA256
        if em01_root is not None:
            fingerprints["frozen EM01 memory"] = EM01_MEMORY_SHA256
        manifest = {"rules": selected, "code": fingerprints, "scope": "research-only",
                    "effects": ["READ_ONLY"], "external_gold_promotion": False}
        return cls(selected, {**manifest, "release_id": "OA:SF01:ELU:" + canonical_sha(manifest),
                              "governance": native_grants(selected, em01_root, fingerprints) if em01_root else
                              {"engine": "closed local research manifest", "trace": []}}, em01_root)

    def without(self, *rule_ids):
        remaining = [entry["grammar_id"] for entry in self.rules if entry["grammar_id"] not in rule_ids]
        return self.compile(remaining, self._em01_root)

    def restore(self, *rule_ids):
        cohort = set(rule_ids) | {entry["grammar_id"] for entry in self.rules}
        return self.compile(cohort, self._em01_root)

