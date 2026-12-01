# Semantic Capability Map — Mandarin First

## Scope

The target is broad linguistic and conversational semantic competence, not an encyclopedia of all world facts. Factual/domain knowledge should be handled by separately sourced knowledge domains and connected through explicit entities and relations.

Mandarin Chinese is the first language profile. Cantonese, other Sinitic varieties and Classical Chinese must be separate profiles with their own source and annotation contracts; do not silently mix them into Standard Mandarin.

## Capability levels

| ID | Capability | Required content | Runtime behavior |
|---|---|---|---|
| LEX-01 | Lexical semantics | forms, lemmas, senses, polysemy, synonymy, antonymy, hypernymy, meronymy, semantic features | resolve source-scoped sense candidates and preserve ambiguity |
| MOR-01 | Morphology and word formation | morphemes, affixation, compounding, reduplication, classifiers, lexicalization | analyze word-internal structure and productive patterns |
| POS-01 | Lexical category | noun, verb, adjective, adverb, function words, particles, classifiers, auxiliaries | assign context-sensitive category candidates |
| SYN-01 | Constituency syntax | phrases, clauses, phrase structure, clause types | build constituent structures |
| SYN-02 | Dependency syntax | head/dependent, relation labels, coordination, subordination | build directed dependency structures |
| SYN-03 | Valency and argument structure | argument slots, optionality, control, raising, alternations | bind predicate arguments under constraints |
| CON-01 | Construction grammar | 把字句、被字句、兼语、连动、存现、话题结构、比较、结果补语、趋向补语等 | recognize form-meaning pairings and construction-specific constraints |
| SEM-01 | Compositional semantics | lexical meaning, phrase composition, typed functions, variable binding | compose meanings deterministically |
| SEM-02 | Predicate-argument semantics | predicate senses, rolesets, ARG labels, adjuncts | bind arguments without global role assumptions |
| SEM-03 | Frame semantics | frames, frame elements, target units, nested roles | construct event/situation representations |
| EVT-01 | Event and state semantics | events, states, changes, participants, time, location, causation | represent event structure and state transitions |
| LOG-01 | Operators and scope | negation, quantification, modality, aspect, tense, conditionals, comparison | preserve operator scope and alternatives |
| LOG-02 | Factivity and propositional attitude | know, believe, claim, deny, doubt, regret, report, evidence and speaker stance | distinguish truth commitments from reported propositions |
| DIS-01 | Reference and anaphora | pronouns, zero anaphora, coreference, bridging, deixis | maintain entity/event identity across clauses and turns |
| DIS-02 | Ellipsis and information structure | omitted arguments, topic-comment, focus, contrast, repair | recover only when evidence supports it; otherwise remain unknown |
| DIS-03 | Discourse relations | cause, condition, contrast, elaboration, sequence, concession, purpose | build multi-event and cross-sentence structures |
| PRG-01 | Pragmatics | speech acts, presupposition, implicature, indirect speech acts, politeness, stance | distinguish literal content from context-sensitive intent |
| DLG-01 | Dialogue state | turns, speakers, dialogue acts, adjacency pairs, topic, commitments | maintain explicit multi-turn state |
| DLG-02 | Dialogue repair | clarification, correction, self-repair, user correction, reference update | revise local interpretation with traceable reasons |
| DLG-03 | Conversational coherence | topic continuity, context window, ellipsis, implicit reference, discourse memory | maintain coherent multi-turn interpretation |
| GOAL-01 | Semantic-to-action interface | typed entities, roles, scope, preconditions, authority, ambiguity | produce Goal candidates for existing native validation |

## Profiles and coverage dimensions

Every capability must be measured across:
- written versus spoken Mandarin;
- formal versus colloquial register;
- single sentence versus multi-sentence discourse;
- simple versus nested structure;
- common versus rare lexical items;
- native versus learner language;
- modern versus classical language;
- domain and genre;
- explicit versus implicit arguments;
- neutral versus negated / conditional / modal contexts.

## Completion criteria for this task

This task must:
1. audit every capability above against actual implementation;
2. map at least one suitable source or explicit knowledge-production route to every P0 capability;
3. implement and test the first broad tranche across all major levels;
4. identify the remaining gaps with evidence.

It must not declare the whole map complete because a source was downloaded or a schema exists.

## SF01 evidence by capability

Source routing and pre-injection capability are documented in [CAPABILITY_AUDIT.md](CAPABILITY_AUDIT.md). This table describes the activated release and the evaluation boundary. The per-capability figures in the machine report overlap because a document can exercise several capabilities.

| ID | SF01 boundary | Owning executable evidence or gap |
|---|---|---|
| LEX-01 | PARTIAL | Source-scoped COW candidates 19/19, including absent-form control; reviewed Class distinguishes project senses in bounded context. Eight historical reverse ILI paths quarantined. |
| MOR-01 | PARTIAL | Explicit modifier, classifier and reduplication Defs. Authored morph tests and 3/3 relevant sealed turns, including a type control. |
| POS-01 | PARTIAL | Typed candidate categories and native UPOS/XPOS in separate views. No standardized open POS score. |
| SYN-01 | PARTIAL | GE03 chart ancestry supplies constituent paths; project grammar covers limited nominal, clause and complement forms. |
| SYN-02 | PARTIAL | All 9,751 authentic UD examples preserve native edges. Runtime projects its own governor/role arc view. Open UD parser LAS/UAS not measured. |
| SYN-03 | PARTIAL | Typed frame valency combines subject, topic, 把 and 被. Result and role constraints verified on compatible particles and negative types. |
| CON-01 | PARTIAL | 82 executable rules over 35 families and 200 train-only native structural candidates. 2,295 official source TEST construction annotations retained separately. |
| SEM-01 | PARTIAL | Selected chart nodes combine scoped child IR through registered Def operations; 16/22 new composition cases passed. |
| SEM-02 | PARTIAL | Role/value micro F1 0.7875. Identity and location mismatches still present. |
| SEM-03 | PARTIAL | 52 predicate-frame lexemes, nested attitude controls, one CFN source documentation fixture. No general cross-scheme frame gold. |
| EVT-01 | PARTIAL | Explicit Event/Relation values, temporal/sequence/result semantics and bounded local state. No world fact write. |
| LOG-01 | PARTIAL | Typed negation, modality, condition and aspect; order of scope tested. Operator/factivity/relation fields micro F1 0.9714. |
| LOG-02 | PARTIAL | Factive vs non-factive readings and quote content. No projection to verified facts. Open embedded discourse remains limited. |
| DIS-01 | PARTIAL | Conservative single-antecedent resolution, ambiguous reference and clarification. Topic-shift distractor failure retained. |
| DIS-02 | PARTIAL | Bounded typed ellipsis and topic instances. Several omitted-argument and topic templates still fail. |
| DIS-03 | PARTIAL | Explicit condition, cause, concession and sequence. Authentic multi-document discourse gold pending. |
| PRG-01 | PARTIAL | Explicit request, question and statement controls. Indirect intent, politeness and implicature remain unverified. |
| DLG-01 | PARTIAL | Versioned local state, turn pointers and evidence. Published and factual state remains outside the research session. |
| DLG-02 | PARTIAL | Explicit local correction and clarification tests passed in development; heldout rephrasing failures retained. |
| DLG-03 | PARTIAL | 11/18 heldout turns and 2/8 full dialogue sequences; no open dialogue competence claim. |
| GOAL-01 | PARTIAL | Typed request generates an unauthorized, non-executable GoalCandidate. Polar and negated controls emit none. |

The release targets modern simplified-script Mandarin research inputs. Standard native written, pedagogical, L2 learner, Hong Kong written Chinese and Cantonese data remain distinct. Spoken and classical validation, human-adjudicated semantic gold, and domain-wide holdout are pending. The authentic written test uses the official split and exact document-text checks, with no source document ID available. Construction- and predicate-family holdout examples probe abstention, while transfer scores probe new combinations inside covered families.


