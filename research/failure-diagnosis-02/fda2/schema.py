"""Codex, 2026-12-02. Validate the closed keyword subset used by the FDA-02 schema."""
import re

from .core import digest


TYPES = {"object": dict, "array": list, "integer": int, "boolean": bool, "string": str, "null": type(None)}
KEYWORDS = {"$schema", "$id", "$defs", "title", "$ref", "type", "required", "properties", "additionalProperties",
            "items", "minItems", "uniqueItems", "const", "pattern", "minLength", "minimum", "anyOf"}


def validate(instance, schema):
    """Use the bundled schema without making external lookups or ignoring keywords."""
    def check(value, rule, where):
        if rule.keys() - KEYWORDS:
            raise ValueError("unknown keyword in the FDA schema")
        if "$ref" in rule:
            ref = rule["$ref"]
            if not ref.startswith("#/$defs/"):
                raise ValueError("FDA schema references must be local definitions")
            check(value, schema["$defs"][ref.removeprefix("#/$defs/")], where)
        if "anyOf" in rule:
            for alternative in rule["anyOf"]:
                try:
                    check(value, alternative, where)
                    break
                except TypeError:
                    continue
            else:
                raise TypeError(f"{where}: no anyOf member matches")
        kinds = rule.get("type", ())
        if isinstance(kinds, str):
            kinds = [kinds]
        if kinds and all(type(value) is not TYPES[name] for name in kinds):
            raise TypeError(f"{where}: incorrect type")
        if "const" in rule and rule["const"] != value:
            raise TypeError(f"{where}: const differs")
        if isinstance(value, dict):
            if set(rule.get("required", ())) - value.keys():
                raise TypeError(f"{where}: required property missing")
            properties = rule.get("properties", {})
            for key, item in value.items():
                child_rule = properties.get(key, rule.get("additionalProperties"))
                if child_rule is not None:
                    check(item, child_rule, f"{where}/{key}")
        elif isinstance(value, list):
            if len(value) < rule.get("minItems", 0):
                raise TypeError(f"{where}: minimum size not met")
            if rule.get("uniqueItems") and len({digest(item) for item in value}) != len(value):
                raise TypeError(f"{where}: repeated item")
            if "items" in rule:
                for index, item in enumerate(value):
                    check(item, rule["items"], f"{where}/{index}")
        elif isinstance(value, str):
            if len(value) < rule.get("minLength", 0) or ("pattern" in rule and not re.search(rule["pattern"], value)):
                raise TypeError(f"{where}: string constraint violated")
        elif type(value) is int and value < rule.get("minimum", value):
            raise TypeError(f"{where}: minimum value not met")

    check(instance, schema, "$")
    return True
