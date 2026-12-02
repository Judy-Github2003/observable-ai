"""Codex, 2026-12-02. Exact sense keys for linked identities within one source release."""
from functools import lru_cache

from scvc02.engine import canonical


class ExactSenseKeys:
    def __init__(self, source_lexemes):
        self.lookup = source_lexemes
        self.exact = lru_cache(maxsize=8192)(self._exact)

    def _exact(self, surface, sense, semantic_type):
        for lexeme in self.lookup(surface):
            feature = lexeme.value
            if (lexeme.key == sense and lexeme.semantic_type == semantic_type
                    and getattr(feature, "namespace", None) == "HowNet KDML"
                    and getattr(feature, "native_identity", None)):
                # Preserve spelling, type, source namespace and exact native
                # sense ID. Synsets, broad types and glosses give no equality.
                return ("HowNet KDML", feature.native_identity, semantic_type,
                        tuple(feature.root_terms), tuple(feature.native_roles))
        return None

    def graph(self, graph):
        aliases = []

        def key(node, path=()):
            if isinstance(node, list):
                return [key(part, (*path,index)) for index,part in enumerate(node)]
            if not isinstance(node, dict):
                return node
            rebuilt = {name:key(value, (*path,name)) for name,value in node.items()}
            if node.get("kind") == "entity" and node.get("sense"):
                exact = self.exact(node["name"],node["sense"],node.get("type"))
                if exact:
                    rebuilt["sense"] = exact
                    aliases.append({"path":path,"source_sense":node["sense"],"exact_source_key":exact})
            return rebuilt

        return canonical(key(graph)), aliases
