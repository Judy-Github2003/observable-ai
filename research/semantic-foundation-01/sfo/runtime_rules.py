"""Executable research Grammar records independent of the engine implementation.

Codex, 2026-12-01. Each entry has a stable identity; families share typed Defs.
"""

PROFILE = "zh-Hans-Mandarin-Modern"
PREFIX = "OA:SF01:G:"


def entries():
    records = []

    def add(short, lhs, slots, operation, *, family, level="CONSTRUCTION", **params):
        records.append({"grammar_id": PREFIX + short, "version": "1.0.0", "lhs": lhs,
                        "slots": slots.split(), "operation": operation, "params": params,
                        "family": family, "level": level, "language_profile": PROFILE,
                        "evidence_ids": [f"OA:SF01:TEACHER:{operation}"]})

    add("clause-subject", "S", "NP VP", "bind", family="subject")
    add("event-transitive", "VP", "VT NP", "event", family="active", predicate=0, obj=1)
    add("event-transitive-aspect", "VP", "VT ASPECT NP", "event", family="active", predicate=0, asp=1, obj=2)
    add("event-transitive-final-aspect", "VP", "VT NP ASPECT", "event", family="active", predicate=0, obj=1, asp=2)
    add("event-transitive-object-gap", "VP", "VT", "event", family="ellipsis", predicate=0, omitted=True)
    add("event-transitive-aspect-gap", "VP", "VT ASPECT", "event", family="ellipsis", predicate=0, asp=1, omitted=True)
    add("event-intransitive", "VP", "VI", "event", family="active", predicate=0, transitive=False)
    add("event-intransitive-aspect", "VP", "VI ASPECT", "event", family="active", predicate=0, asp=1, transitive=False)
    add("event-transfer", "VP", "VD NP NP", "event", family="transfer", predicate=0, extra=1, obj=2)
    add("event-transfer-aspect", "VP", "VD ASPECT NP NP", "event", family="transfer", predicate=0, asp=1, extra=2, obj=3)
    add("event-transfer-ellipsis", "VP", "VD NP", "event", family="ellipsis", predicate=0, extra=1, omitted=True)
    add("event-transfer-aspect-ellipsis", "VP", "VD ASPECT NP", "event", family="ellipsis", predicate=0, asp=1, extra=2, omitted=True)
    add("event-placement", "VP", "VL NP NP", "event", family="placement", predicate=0, obj=1, extra=2)
    add("event-placement-aspect", "VP", "VL ASPECT NP NP", "event", family="placement", predicate=0, asp=1, obj=2, extra=3)

    add("ba-transitive", "VP", "BA NP VT", "event", family="ba", predicate=2, obj=1)
    add("ba-transitive-aspect", "VP", "BA NP VT ASPECT", "event", family="ba", predicate=2, obj=1, asp=3)
    add("ba-transfer", "VP", "BA NP VD NP", "event", family="ba", predicate=2, obj=1, extra=3)
    add("ba-transfer-aspect", "VP", "BA NP VD ASPECT NP", "event", family="ba", predicate=2, obj=1, asp=3, extra=4)
    add("ba-placement", "VP", "BA NP VL NP", "event", family="ba", predicate=2, obj=1, extra=3)
    add("ba-placement-trailing-aspect", "VP", "BA NP VL NP ASPECT", "event", family="ba", predicate=2, obj=1, extra=3, asp=4)
    add("ba-placement-aspect", "VP", "BA NP VL ASPECT NP", "event", family="ba", predicate=2, obj=1, asp=3, extra=4)
    add("bei-transitive", "S", "NP BEI NP VT", "event", family="bei", predicate=3, obj=0, subject=2)
    add("bei-transitive-aspect", "S", "NP BEI NP VT ASPECT", "event", family="bei", predicate=3, obj=0, subject=2, asp=4)
    add("bei-transfer", "S", "NP BEI NP VD NP", "event", family="bei", predicate=3, obj=0, subject=2, extra=4)
    add("bei-transfer-aspect", "S", "NP BEI NP VD ASPECT NP", "event", family="bei", predicate=3, obj=0, subject=2, asp=4, extra=5)
    add("bei-placement", "S", "NP BEI NP VL NP", "event", family="bei", predicate=3, obj=0, subject=2, extra=4)
    add("bei-placement-aspect", "S", "NP BEI NP VL NP ASPECT", "event", family="bei", predicate=3, obj=0, subject=2, extra=4, asp=5)
    add("bei-agent-gap", "S", "NP BEI VT ASPECT", "event", family="bei", predicate=2, obj=0, asp=3, suppressed=True)

    add("quantity-classifier", "NP", "NUM CL NP", "quantity", family="quantity", level="MORPHOLOGY")
    add("nominal-modify", "NP", "ADJ NP", "modify", family="modifier", level="SYNTAX", nominal=1)
    add("nominal-modify-de", "NP", "ADJ DE NP", "modify", family="modifier", level="SYNTAX", nominal=2)
    add("nominal-relative", "NP", "NP VT ASPECT DE NP", "relative", family="relative", level="SYNTAX")
    add("nominal-coordinate", "NP", "NP AND NP", "join", family="coordination", level="SYNTAX")
    add("nominal-localizer", "NP", "NP AT NP", "nominal_location", family="localizer", level="SYNTAX")
    add("repeat-verb-aa", "MORPH", "VT VT", "repeat", family="reduplication", level="MORPHOLOGY", last=1)
    add("repeat-verb-a1a", "MORPH", "VT NUM VT", "repeat", family="reduplication", level="MORPHOLOGY", last=2)
    add("repeat-adj-aa", "MORPH", "ADJ ADJ", "repeat", family="reduplication", level="MORPHOLOGY", last=1)
    add("repeat-action", "VP", "MORPH NP", "repeat_action", family="reduplication", level="MORPHOLOGY")
    add("relation-location", "S", "NP AT NP", "relation", family="location", relation="AT")
    add("relation-existing", "S", "NP HAVE NP", "relation", family="existential", relation="EXISTS")
    add("relation-comparison", "S", "NP BI NP ADJ", "relation", family="comparison", relation="COMPARE")

    add("scope-prefix", "VP", "OP VP", "prefix", family="scope", level="SCOPE")
    add("scope-prefix-clause", "S", "OP S", "prefix", family="scope", level="SCOPE")
    for left, link, rel in (
        ("IF", "THEN", "CONDITION"), ("BECAUSE", "THUS", "CAUSE"), ("ALTHOUGH", "BUT", "CONCESSION")
    ):
        code = rel.lower()
        add(code, "S", f"{left} S {link} S", "connect", family=code, level="DISCOURSE", relation=rel, left=1, right=3)
        add(code + "-comma", "S", f"{left} S SEP {link} S", "connect", family=code, level="DISCOURSE", relation=rel, left=1, right=4)
    add("standalone-contrast", "S", "S SEP BUT S", "connect", family="contrast", level="DISCOURSE", relation="CONTRAST", left=0, right=3)
    add("standalone-sequence", "S", "S SEP AFTER S", "connect", family="sequence", level="DISCOURSE", relation="SEQUENCE", left=0, right=3)
    add("attitude", "S", "NP ATT S", "attitude", family="factivity", level="SCOPE")
    add("serial-motion", "VP", "GO NP VP", "serial", family="serial")
    add("pivotal-request", "S", "NP PIV NP VP", "pivotal", family="pivotal")
    add("topic-object", "S", "NP SEP NP VP", "topic", family="topic", level="DISCOURSE")
    add("repair-plain", "R", "REPAIR NP", "repair", family="repair", level="DIALOGUE", index=1)
    add("repair-comma", "R", "REPAIR SEP IS NP", "repair", family="repair", level="DIALOGUE", index=3)
    add("repair-is", "R", "REPAIR IS NP", "repair", family="repair", level="DIALOGUE", index=2)
    add("repair-contrast", "R", "NOTIS NP SEP IS NP", "repair", family="repair", level="DIALOGUE", index=4, rejected=1)
    add("clarify-reference", "R", "IS NP", "clarify", family="clarification", level="DIALOGUE")
    add("speaker-request", "R", "PIV VP", "request", family="speech_act", level="PRAGMATICS")
    add("condition-infix", "S", "IF S SEP NP THEN VP", "marked_connect", family="condition", level="DISCOURSE")
    add("condition-infix-bare", "S", "IF S NP THEN VP", "marked_connect", family="condition", level="DISCOURSE", comma=False)
    add("condition-no-consequent-marker", "S", "IF S SEP S", "connect", family="condition", level="DISCOURSE", relation="CONDITION", left=1, right=3)
    add("causal-clause-order", "S", "S SEP BECAUSE S", "connect", family="cause", level="DISCOURSE", relation="CAUSE", left=3, right=0)
    add("purpose-clause", "S", "PURPOSE S SEP S", "connect", family="purpose", level="DISCOURSE", relation="PURPOSE", left=3, right=1)
    add("sequence-elliptic", "S", "S SEP AFTER VP", "connect", family="sequence", level="DISCOURSE", relation="SEQUENCE", left=0, right=3)
    add("sequence-actor-first", "S", "NP FIRST VP SEP AFTER VP", "shared_sequence", family="sequence", level="DISCOURSE", second=5)
    add("sequence-actor-first-bare", "S", "NP FIRST VP AFTER VP", "shared_sequence", family="sequence", level="DISCOURSE", second=4)
    add("motion-destination", "VP", "GO NP", "motion", family="motion")
    add("purpose-shared-subject", "S", "PURPOSE VP SEP S", "purpose_control", family="purpose", level="DISCOURSE")
    add("quote-with-punctuation", "S", "QOPEN S STOP QCLOSE", "quote", family="quote", level="SCOPE", marker=2)
    add("quote", "S", "QOPEN S QCLOSE", "quote", family="quote", level="SCOPE")
    add("attitude-quote", "S", "NP ATT COLON S", "attitude", family="factivity", level="SCOPE", body_index=3)
    add("temporal-adjunct-vp", "VP", "TIME VP", "temporal", family="time", level="SCOPE")
    add("temporal-adjunct-clause", "S", "TIME S", "temporal", family="time", level="SCOPE")
    add("productive-resultative-active", "VP", "VT RESULT ASPECT NP", "resultative", family="resultative", predicate=0, result=1, obj=3, asp=2)
    add("productive-resultative-ba", "VP", "BA NP VT RESULT ASPECT", "resultative", family="resultative", predicate=2, result=3, obj=1, asp=4)
    add("productive-resultative-bei", "S", "NP BEI NP VT RESULT ASPECT", "resultative", family="resultative", predicate=3, result=4, obj=0, asp=5, subject=2)
    add("question-object", "S", "NP VT WH", "question", family="question", query_role="object")
    add("question-subject", "S", "WH VT NP", "question", family="question", query_role="subject")
    add("question-location", "S", "NP AT WH", "question", family="question", query_role="location")
    return records