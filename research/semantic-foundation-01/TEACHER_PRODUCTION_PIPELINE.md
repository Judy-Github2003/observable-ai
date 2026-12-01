# Offline Teacher and Codex Knowledge Production Pipeline

## 1. Operating principle

External LLMs are permitted as offline teachers until the student reaches the complete-dialogue milestone. They help prepare knowledge; they do not perform the student's runtime semantic interpretation.

## 2. Pipeline stages

1. **Source lock** — freeze source release, source files, license, source IDs and hashes.
2. **Source extraction** — parse official source annotations without changing native labels.
3. **Teacher analysis** — Codex may ask ChatGPT / DeepSeek or another authorized teacher for candidate explanations, grammar entries, role analyses and examples.
4. **Candidate generation** — produce candidate OA-Grammar entries, OA-Treebank views, minimal pairs and teaching units.
5. **Structural validation** — schemas, source IDs, offsets, role namespaces, type constraints and cross-reference integrity.
6. **Independent comparison** — compare against upstream gold, a genuinely independent parser / annotator, or a separate adjudication process.
7. **Conflict handling** — preserve disagreement and competing analyses; do not majority-vote correlated models.
8. **Review and promotion** — assign OA-AES status and quality vector.
9. **Student packaging** — convert accepted material into explicit Class / Grammar / Def / ELU / Evidence.
10. **Student validation** — run deterministic semantic operations and source-disconnected tests.
11. **Release** — versioned manifest, hashes, dependency lock, activation and rollback receipt.

## 3. What Codex may produce

- grammar inventory and formal descriptions;
- examples, counterexamples and minimal pairs;
- candidate syntactic and semantic annotations;
- candidate semantic composition code;
- documentation and teaching units;
- tests, edge cases and regression fixtures;
- gap analysis and resource acquisition reports.

## 4. What Codex may not do

- mark its own generated annotations `SOURCE_GOLD`;
- silently replace source annotations;
- use a source's train/test labels in a way that leaks test information;
- infer data redistribution rights from a repository's code license;
- merge different annotation theories without an explicit crosswalk;
- claim that the student learned a capability merely because Codex generated a Def;
- insert neural semantic inference or API calls into the student runtime.

## 5. Prompt and model provenance

For each teacher run record:
- provider and model ID/version if exposed;
- date/time;
- prompt template ID and SHA-256;
- request configuration where available;
- raw output SHA-256;
- parsing / transformation code version;
- source records used;
- review and adjudication outcome.

Do not record secrets or API keys. If the provider does not expose a stable model version, record that uncertainty.

## 6. Scale and quality strategy

Use batch generation for breadth, then stratified independent review:
- common and rare constructions;
- polysemy;
- discontinuous constructions;
- nested roles;
- negative / scope-sensitive cases;
- discourse and multi-turn cases;
- domain and register changes.

Review samples by source, model, grammar family and failure type. Any discovered systematic error triggers quarantine of the affected batch, not silent patching of isolated examples.

## 7. Reproducibility

The same frozen source bytes, prompt template, model identifier (where available), parser and schema must produce a reproducible receipt. LLM outputs may be nondeterministic; preserve the actual raw output and do not promise deterministic regeneration where the provider does not guarantee it.
