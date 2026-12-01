# Detached examiner

The examiner projects labels from the frozen, source-derived cohort. The reference code has no student imports and reads neither student snapshots nor arm outputs when it creates the exam.

- Development and held-out question objects are disjoint. Their identifiers are deterministic hashes of the typed request. The request-only decks expose only an opaque identifier and a typed query.
- Every arm receives the same request-only deck. Expected answers reflect TRAIN availability, and withheld probes refer to actual DEV or HELDOUT records absent from TRAIN. Any additional unrestricted lookup run needs a separate label.
- Case caps are fixed in examiner/cases.py. Eligible counts and shortfalls are written to the freeze receipt. Ranking hashes the fixed seed, typed request, split and stratum. The selector preserves source identity and deduplicates exact typed queries across strata and splits. Exact queries embedded in teaching units are excluded when the lessons file is supplied.
- Two-edge paths require an observed path through three distinct records. Reverse relation probes require that the queried arc be unsupported in TRAIN. Sememe paths use roles on source nodes and retain root alternatives. Shared spelling is exercised both as a candidate lookup and as a challenge to identity.
- Revocation selects a real COW synset with dependent records and an unaffected HowNet witness. Private labels cover baseline, revoked and restored snapshots. The frozen evaluation covers structured knowledge use. Native legacy regression is run separately through existing project entry points.

Run from the research directory with the frozen Foundation validation dependencies available.

    python -m examiner generate --cohort <private/cohort.json> --lessons <private/lessons.json> --out <private/exam>
    python -m examiner verify --exam <private/exam>
    python -m examiner grade --gold <private/exam/gold.json> --answers <private/arm.json> --out <aggregate.json>
    python -m examiner grade-revocation --gold <private/exam/revocation_gold.json> --answers <private/revocation.json> --out <aggregate_revoke.json>

Each ordinary answer must carry case_id, status, result and evidence_ids. Scoring requires exact status and JSON result equality, and refuses missing, extra or duplicate case identifiers. Supported results with evidence identifiers are counted separately. Error details and frozen request and label files remain local. Publish the protocol, receipts, hashes and aggregate figures.
