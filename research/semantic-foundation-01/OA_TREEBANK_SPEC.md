# OA-Treebank — Multi-View Language Observation Format

## 1. Purpose

OA-Treebank stores language observations with multiple coexisting annotation views. It must not force constituency, dependency, construction, predicate-argument, frame and discourse annotations into one flattened graph.

## 2. Document-level fields

- document ID, source ID, release and source-native document ID;
- exact raw text and SHA-256;
- language profile, script, dialect, genre, domain and register;
- speaker / turn metadata where permitted;
- split and provenance;
- source license lineage;
- original offset convention.

## 3. Sentence-level views

Each sentence may carry any available subset of:
- tokenization and segmentation;
- lemma, UPOS, XPOS and morphology;
- constituency tree;
- dependency graph;
- construction instances and target spans;
- predicate instances and source-specific rolesets;
- predicate arguments with source-native role labels;
- frame instances and frame elements, including nested roles;
- event / state graph;
- operators: negation, modality, tense, aspect, quantification, comparison, condition and scope;
- entity and mention spans;
- coreference and zero-anaphora links;
- discourse relation nodes;
- dialogue act and turn relation;
- pragmatic / factivity annotations.

A missing view is `NOT_ANNOTATED`, not an empty semantic structure.

## 4. Offset contract

- Preserve exact original text.
- Canonical offsets: zero-based, half-open Unicode-codepoint spans.
- Store source-native offsets and source convention.
- Convert only with deterministic, tested alignment.
- Do not normalize raw text in place.
- Store normalized views and reversible alignment maps separately.
- If alignment cannot be proven, mark the span unresolved.

## 5. Source-native preservation

Every annotation object must preserve:
- source scheme;
- source release;
- native ID and native label;
- native relation direction;
- source record ID;
- source file hash;
- conversion version;
- evidence ID.

## 6. Quality and split rules

- Keep original source train/dev/test splits.
- Do not merge train/test material across resources without document-level deduplication.
- Use document, chapter, speaker, predicate-family and construction-family splits where appropriate.
- Prevent near-duplicate sentences and same-document leakage.
- Separate synthetic examples from authentic corpus sentences.
- Separate learner-language examples from native-speaker examples.
- Preserve inter-annotator disagreements where available.
