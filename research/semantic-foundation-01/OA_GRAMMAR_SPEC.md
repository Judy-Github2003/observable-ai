# OA-Grammar — Explicit Grammar and Construction Knowledge

## 1. Purpose

OA-Grammar is the project-owned, source-grounded catalogue of Chinese grammar and constructions. It is not a pile of regex templates. It must represent form, meaning, constraints, alternatives, examples and evidence in a form that can be compiled into deterministic semantic operations.

## 2. Required grammar entry

Each entry must include:
- stable `grammar_id` and version;
- language profile and register;
- level: morphology, syntax, construction, semantics, scope, discourse, pragmatics or dialogue;
- canonical name and aliases;
- formal pattern / structural description;
- required and optional constituents;
- discontinuity / ordering / omission constraints;
- lexical and category constraints;
- semantic slots and typed role constraints;
- composition operation and output semantic type;
- scope, aspect, tense, modality and polarity behavior where relevant;
- discourse / pragmatic conditions where relevant;
- positive examples;
- negative examples;
- minimal pairs;
- permitted variants;
- counter-analyses and competing theories;
- known exceptions and unresolved cases;
- source and evidence IDs;
- status and review history;
- mapping to Class / Def / ELU / semantic IR.

## 3. Avoid overfitting to surface templates

- Do not equate a single function word with a complete construction.
- Do not assume a construction is contiguous or one-token-triggered.
- Preserve discontinuous and multiword targets.
- Distinguish form similarity from semantic identity.
- Separate lexical valency from constructional meaning.
- Keep lexical, syntactic, semantic and pragmatic constraints explicit.
- Record ambiguity rather than forcing a single analysis.

## 4. Executable representation

A grammar entry is declarative knowledge. It may compile to deterministic functions or typed pattern-matching code.

A compiled semantic operation must expose:
- accepted input types;
- structural preconditions;
- role-binding constraints;
- output type;
- scope behavior;
- failure / ambiguity states;
- evidence references;
- deterministic execution trace.

Do not generate a Def for every grammar entry. Def is reserved for an actual reusable executable capability with a tested contract.

## 5. First grammar domains

The first tranche must cover:
- word formation and reduplication;
- phrase and clause structures;
- topic-comment and disposal/passive constructions;
- serial verbs, pivotal constructions, existential and comparative constructions;
- resultative and directional complements;
- relative clauses and nominal modification;
- coordination and subordination;
- predicate valency and alternations;
- negation, modality, aspect and scope;
- conditionals, causality, concession and contrast;
- information structure, ellipsis and zero anaphora;
- dialogue acts, clarification and repair.

## 6. Competing analyses

One surface expression may have multiple source-backed analyses. Store them as competing candidates with separate evidence. The runtime may select one only when the available context and contracts support it; otherwise return `AMBIGUOUS` or `UNKNOWN`.
