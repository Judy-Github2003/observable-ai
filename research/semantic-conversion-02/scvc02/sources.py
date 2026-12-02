"""Read-only bridge from pinned source observations to scoped research contracts.

Codex, 2026-12-02. Evidence ownership stays with the source record or member.
"""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
from unicodedata import normalize

from .teacher import Lexeme


SOURCE_ALIAS = {
    "AS-SRL": "AS-SRL",
    "COW": "COW-1.1",
    "CROSSWOZ": "CROSSWOZ",
    "DOCFEE": "DOCFEE",
    "GCDT": "GCDT",
    "HOWNET": "HOWNET-OPEN",
    "MICLS": "MICLS",
    "RISAWOZ": "RISAWOZ-NLU",
    "UD": "UD-CHINESE-GSD",
}
SENSE_POS = {
    "noun": "N",
    "adj": "ADJ",
    "verb": "V",
    "adv": "ADV",
}
COW_POS = {"n": "N", "a": "ADJ", "s": "ADJ", "v": "V", "r": "ADV"}

# A root mapping adds a positive type constraint only to the specific sense.
# A generic/unmapped native root provides no narrower type claim.
ROOT_TYPES = {
    "human|人": "person",
    "animal|动物": "animal",
    "bird|禽": "animal",
    "beast|走兽": "animal",
    "fruit|水果": "fruit",
    "food|食物": "food",
    "place|地方": "location",
    "InstitutePlace|场所": "location",
    "location|位置": "location",
    "institution|机构": "organization",
    "organization|组织": "organization",
    "document|文书": "document",
    "tool|用具": "tool",
    "Vehicle|交通工具": "vehicle",
    "Time|时间": "time",
}
BASE_TYPES = {"N": "entity", "ADJ": "property", "V": "event", "ADV": "manner"}
OBSERVATION_KINDS = frozenset({"construction", "valency", "event", "discourse", "dialogue",
                               "lexical_relation", "dialogue_slot", "micls_context"})


def readonly(path):
    """Open an existing SQLite snapshot with no possibility of writes."""
    if path is None:
        return None
    path = Path(path).resolve(strict=True)
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    connection.execute("PRAGMA query_only=1")
    return connection


def _surface(text):
    return normalize("NFC", text.strip())


def _how_net(surface, row, *, extended_types=False):
    value = row["semantic_payload"]
    category = SENSE_POS.get(value["pos"])
    if category is None:
        return None
    roots = {branch[0]["name"] for branch in value["definition_tree"] if branch}
    root_types = {ROOT_TYPES.get(root) for root in roots}
    semantic_type = next(iter(root_types)) if len(root_types) == 1 and None not in root_types else BASE_TYPES[category]
    features = None
    evidence = tuple(row["evidence_ids"])
    if extended_types:
        from .source_lexical import hownet_projection
        projected, features = hownet_projection(value, ROOT_TYPES)
        if projected is not None:
            semantic_type = projected
            evidence += features.type_contracts
    return Lexeme(surface, row["record_id"], category, semantic_type,
                  evidence, features)


class SourceContracts:
    """Existing release plus an optional compiled overlay, both immutable.

    support keys are semantic construction/discourse/act IDs, predicate
    surfaces for valency, or domain|cue for events. Returned IDs are optional
    support for the source-scoped contract. They cannot license world writes.
    """

    def __init__(self, path=None, disabled=(), overlay=None, *, context_overlay=None):
        if isinstance(path, (str, Path)):
            path = Path(path)
        if isinstance(overlay, (str, Path)):
            overlay = Path(overlay)
        if path is not None and path.is_dir():
            if overlay is None and (path / "source_contracts.sqlite").is_file():
                overlay = path / "source_contracts.sqlite"
            path = path / "release.sqlite"
        if path is not None and overlay is None:
            adjacent = path.with_name("source_contracts.sqlite")
            overlay = adjacent if adjacent.is_file() else None
        self.disabled = frozenset(SOURCE_ALIAS.get(name.upper(), name.upper()) for name in disabled)
        self.parent = readonly(path)
        self.overlay = readonly(overlay)
        self.extended_types = "SOURCE-TYPES" not in self.disabled
        self._cow_types = {}
        self._context_overlay = None
        if self.overlay is not None:
            version = self.overlay.execute("PRAGMA user_version").fetchone()[0]
            if version != 2:
                self.close()
                raise ValueError(f"unsupported source-overlay version {version}")
            if self.extended_types and "COW-1.1" not in self.disabled:
                from .source_lexical import cow_upward_index
                self._cow_types = cow_upward_index(self.overlay)
        if context_overlay is not None and "MICLS" not in self.disabled:
            from .micls_context import SCHEME
            self._context_overlay = json.loads(Path(context_overlay).read_bytes())
            if self._context_overlay.get("scheme") != SCHEME:
                self.close()
                raise ValueError("unsupported MiCLS contextual feature overlay")

    def close(self):
        self._lexemes_cached.cache_clear()
        self.support.cache_clear()
        self.contracts.cache_clear()
        for db in (self.parent, self.overlay):
            if db is not None:
                db.close()
        self.parent = self.overlay = None

    def _fetch_lexemes(self, surfaces):
        output = defaultdict(list)
        if not surfaces:
            return output
        # Inputs are values, with a fixed query shape per bounded chunk.
        for offset in range(0, len(surfaces), 480):
            chunk = surfaces[offset:offset + 480]
            placeholders = ",".join("?" for _ in chunk)
            if self.parent is not None and "HOWNET-OPEN" not in self.disabled:
                statement = (f"SELECT query,body FROM knowledge WHERE query IN ({placeholders}) "
                             "AND kind='LEXICAL_SENSE_CLASS' AND source='HOWNET-OPEN' ORDER BY query,id")
                for query, body in self.parent.execute(statement, chunk):
                    candidate = _how_net(query, json.loads(body), extended_types=self.extended_types)
                    if candidate is not None:
                        output[query].append(candidate)
            if self.overlay is not None and "COW-1.1" not in self.disabled:
                statement = (f"SELECT form,identity,category,evidence FROM lexical WHERE form IN "
                             f"({placeholders}) ORDER BY form,identity")
                for form, identity, category, evidence in self.overlay.execute(statement, chunk):
                    proposed_type, features, refs = None, None, ()
                    if category == "N" and self._cow_types:
                        from .source_lexical import cow_projection
                        proposed_type, features, refs = cow_projection(self._cow_types, identity)
                    contract_refs = features.type_contracts if features is not None else ()
                    output[form].append(Lexeme(form, identity, category, proposed_type or BASE_TYPES[category],
                                               (evidence, *contract_refs, *refs), features))
        return output

    @lru_cache(maxsize=16384)
    def _lexemes_cached(self, surface):
        return tuple(self._fetch_lexemes((surface,)).get(surface, ()))

    def lexemes(self, surface):
        return self._lexemes_cached(_surface(surface))

    def lexemes_many(self, surfaces):
        """Fetch a lattice's candidate spans in bounded indexed queries."""
        good = sorted({_surface(surface) for surface in surfaces if isinstance(surface, str) and surface.strip()})
        return {surface: tuple(values) for surface, values in self._fetch_lexemes(good).items()}

    def frames(self, surface):
        """Native annotations can corroborate a teacher frame, never create global roles."""
        return ()

    @lru_cache(maxsize=8192)
    def contracts(self, kind, key):
        """Return scoped contracts, evidence, and positive-attestation counts."""
        if self.overlay is None or kind not in OBSERVATION_KINDS:
            return ()
        rows = self.overlay.execute(
            "SELECT source,pattern,examples,support FROM contract "
            "WHERE kind=? AND key=? ORDER BY source,pattern", (kind, _surface(key)))
        return tuple(
            {"source": source, "pattern": json.loads(pattern), "observation_count": count,
             "evidence": tuple(json.loads(examples)), "force": "MAY"}
            for source, pattern, examples, count in rows if source not in self.disabled
        )

    @lru_cache(maxsize=8192)
    def support(self, kind, key):
        """Return at most two witness IDs per source to bound runtime traces."""
        witnesses = defaultdict(list)
        for contract in self.contracts(kind, key):
            source = contract["source"]
            witnesses[source].extend(witness for witness in contract["evidence"]
                                     if witness not in witnesses[source])
        return tuple(witness for source in sorted(witnesses) for witness in witnesses[source][:2])

    def contextual_senses(self, text, start, stop):
        """Use train-only nearby markers to disambiguate in MiCLS's own namespace."""
        if (self.overlay is None and self._context_overlay is None) or "MICLS" in self.disabled:
            return {"status": "UNKNOWN", "candidates": [], "reason": "source_inactive"}
        if not 0 <= start < stop <= len(text):
            raise ValueError("target offsets must denote a nonempty input span")
        surface = text[start:stop]
        # The separator is reserved in the compiler's keyed representation.
        if "|" in surface:
            return {"status": "UNKNOWN", "candidates": [], "reason": "invalid_target_shape"}
        prefix = _surface(surface) + "|"
        rows = self.overlay.execute(
            "SELECT key,pattern,examples,support FROM contract "
            "WHERE kind='micls_context' AND key>=? AND key<? AND source='MICLS' ORDER BY key,pattern",
            (prefix, prefix + "\U0010ffff")) if self.overlay is not None else ()
        windows = {"left": text[max(0, start - 8):start], "right": text[stop:stop + 8]}
        choices = defaultdict(lambda: {"positive": set(), "negative": set(), "features": set()})
        for key, pattern, evidence, support in rows:
            if not key.startswith(prefix):
                continue
            direction, _, marker = key.removeprefix(prefix).partition("|")
            if direction not in windows or not marker or marker not in windows[direction]:
                continue
            data = json.loads(pattern)
            candidate = choices[data["definition_sha256"]]
            sign = "positive" if data["native_supports"] else "negative"
            candidate[sign].update(json.loads(evidence))
            candidate["features"].add(data["feature"])
        candidates = [
            {"sense": identity, "support": sorted(info["positive"]),
             "counterevidence": sorted(info["negative"]), "features": sorted(info["features"]),
             "eligible": bool(info["positive"] and not info["negative"])}
            for identity, info in sorted(choices.items())
        ]
        if self._context_overlay is not None:
            from .micls_context import feature_choices
            derived, _ = feature_choices(self._context_overlay, text, start, stop)
            merged = {value["sense"]: value for value in candidates}
            for value in derived:
                prior = merged.get(value["sense"])
                if not prior:
                    merged[value["sense"]] = value
                elif not prior["counterevidence"]:
                    merged[value["sense"]] = {**value,
                        "support": sorted(set((*prior["support"], *value["support"]))),
                        "features": sorted(set((*prior["features"], *value["features"]))),
                        "eligible": prior["eligible"] or value["eligible"],
                    }
            candidates = list(merged.values())
        possible = [candidate for candidate in candidates if candidate["eligible"]]
        return {"namespace": "MiCLS candidate definition SHA-256",
                "status": "RESOLVED" if len(possible) == 1 else "AMBIGUOUS" if possible else "UNKNOWN",
                "candidates": candidates, "selection": possible[0] if len(possible) == 1 else None}

    def context_forms(self):
        """Surface inventory for the bounded MiCLS contract index."""
        if "MICLS" in self.disabled:
            return frozenset()
        rows = self.overlay.execute(
            "SELECT DISTINCT substr(key,1,instr(key,'|')-1) FROM contract "
            "WHERE kind='micls_context' AND source='MICLS'") if self.overlay is not None else ()
        scope = self._context_overlay.get("by_form", {}) if self._context_overlay else ()
        return frozenset(surface for (surface,) in rows if surface).union(scope)
