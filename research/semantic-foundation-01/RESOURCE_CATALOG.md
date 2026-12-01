# Resource Catalog — Chinese Semantic Foundation

**Preparation date:** 2026-12-01.
The catalog distinguishes source-reported facts from local acquisition results. Codex must verify the exact release, actual counts, current access route and license before use.

## P0 — primary acquisition / access audit

### Existing lexical foundation

**COW 1.1**
- Official: https://github.com/bond-lab/cow/ and https://bond-lab.github.io/cow/
- Existing Foundation conversion reports 46,189 synsets, 105,175 senses and 82,660 lexical entries.
- Reuse the local, hash-verified NLP-FOUNDATION-01 copy. Do not re-download unless integrity checks fail.
- Preserve the COW source IDs and its `omw-en:2.0` dependency.

**OpenHowNet / HowNet core**
- Official: https://github.com/thunlp/OpenHowNet and https://hownet.thunlp.org/download
- Existing Foundation conversion reports 237,974 sense records and 2,540 sememes.
- Reuse local data only after verifying the exact data-file terms. The API-code MIT license does not establish the core data license.
- Current redistribution rights for core data remain `UNKNOWN`; keep private until resolved.

### Chinese constituency and sentence-pattern syntax

**Chinese Treebank 9.0 — LDC2016T13**
- Official: https://catalog.ldc.upenn.edu/LDC2016T13
- Source-reported: 132,076 sentences, 2,084,387 words, 3,726 text files.
- Genres include newswire, government documents, magazines, broadcast news/conversation, weblogs, forums, text chat and telephone conversations.
- Four formats: raw, segmented, POS-tagged and bracketed.
- LDC states files were automatically verified and manually checked.
- License/access: LDC User Agreement for Non-Members; use the official LDC route. No raw redistribution by default.
- Value: large constituency trees and broad written/spoken genre coverage.
- Limitation: preserve Penn Treebank label conventions; do not equate constituency labels with semantic roles.

**Chinese Sentence Pattern Structure Treebank (SPS) V1.0 — LDC2025T06**
- Official: https://catalog.ldc.upenn.edu/LDC2025T06
- Source-reported: 5,016 sentences and 119,627 tokens from 27 chapters.
- Three annotation layers: lexical sense and structural mode for dynamic words; clause syntax; inter-clause relations in complex sentences and sentence clusters.
- Sources include modern Mandarin and Classical Chinese works: Lu Xun, Mao Zedong, From the Soil, Dream of the Red Chamber, Analects and Mencius.
- LDC says all files were automatically verified and manually checked.
- License/access: LDC User Agreement for Non-Members.
- Value: a distinct Chinese sentence-pattern theory, not merely another UD conversion.
- Limitation: split modern Mandarin and Classical Chinese into separate language profiles during analysis.

### Universal Dependencies

**Universal Dependencies 2.19**
- Official release: https://universaldependencies.org/download.html
- Version 2.19 released 2026-11-15; 402 treebanks across 226 languages.
- Pin the release archive and exact repository commits. Do not assume each individual repository has identical metadata to the aggregate release.

Priority Chinese treebanks:
- **Chinese GSDSimp**: https://universaldependencies.org/treebanks/zh_gsdsimp/ — 4,997 sentences, 123,289 tokens, CC BY-SA 4.0, wiki genre. Lemmas were assigned by program with some manual corrections, not full manual verification. It is already present in Foundation at v2.17; compare and update to v2.19 without overwriting the old version.
- **Chinese-Beginner**: https://universaldependencies.org/treebanks/zh_beginner/ — 2,295 manually annotated sentences, about 20k tokens, levels A1–C1 / HSK1–5, mSUD, based on Chinese Grammar Wiki material (CC BY-NC-SA 3.0). Do not assume the projected 4,300-sentence target has been completed.
- **Chinese-HK**: https://universaldependencies.org/treebanks/zh_hk/ — traditional Chinese, spoken genre, CC BY-SA 4.0.
- **Cantonese-HK**: use the official UD 2.19 treebank entry; keep Cantonese separate from Mandarin.
- **Chinese-CFL**: learner Mandarin treebank; use as a learner-language/error profile, not native-speaker gold.

### Frame semantics and constructions

**CCL-2024 Chinese Frame Semantic Parsing (CFSP)**
- ACL Anthology: https://aclanthology.org/2024.ccl-3.4/
- Source-reported: 22,000 annotated examples and nearly 695 frames.
- Introduces Construction Grammar and expands frame-evoking targets from word-level to construction-level.
- Tasks: frame identification, argument identification and role identification.
- Data route: official CCL/Tianchi task route; access and exact data terms must be checked. The public competition terms describe non-profit scientific research use and restrict commercial use.
- Value: directly relevant to construction-level semantic interpretation.

**CCL-2025 CFSP nested-role extension**
- ACL Anthology: https://aclanthology.org/2025.ccl-2.7/
- Source-reported: 22,000 examples, 703 frames and nested annotations covering 101 semantic roles.
- The 2025 task updates nested-role annotations and evaluates frame, argument and role identification.
- Data route and license: use the official competition / organizer route; do not infer dataset rights from the paper or code repository license.
- Priority: highest for nested event roles and complex semantic composition.

**Chinese Proposition Bank 3.0 — LDC2013T13**
- Official: https://catalog.ldc.upenn.edu/LDC2013T13
- Source-reported: 173,206 verb instances and 14,525 noun instances; 24,642 verbs framed and 26,467 framesets.
- Adds predicate-argument annotations to Chinese Treebank 7.0.
- License/access: LDC User Agreement for Non-Members.
- Preserve predicate sense, roleset and source treebank references. Do not map ARG0/ARG1 globally to Agent/Patient.

### Whole-sentence and discourse semantics

**Chinese Abstract Meaning Representation 2.0 — LDC2021T13**
- Official: https://catalog.ldc.upenn.edu/LDC2021T13
- Source-reported: 20,078 Chinese sentences from CTB 8.0.
- Includes Chinese semantic graphs, concept-to-word and relation-to-word alignments, an English-AMR conversion and Chinese syntactic dependency data.
- License/access: LDC User Agreement for Non-Members.
- Value: whole-sentence semantic graph representation.

**Chinese Parataxis Graph Parsing 2024**
- Project: https://github.com/gertrude95/Chinese-Parataxis-Graph-Parsing
- README describes an event-centered directed semantic graph with event and entity structures, arguments, modality, time/space, entity attributes, inter-event relations, coreference and implicit relation nodes.
- Source-reported task split: 2,000 train / 1,000 dev / 1,000 test / 1,000 blind-test sentences (the README marks the distribution as provisional).
- Labels are coarse for the evaluation task; it does not require fine internal classification of all structures.
- The repository did not expose a LICENSE file during preparation. Set rights to `UNKNOWN` and contact organizers before downloading, adapting or redistributing data. Do not treat the public README as a data license.

**CAMR discourse-level evaluation 2026**
- Project: https://github.com/GoThereGit/Chinese-AMR
- The current README describes discourse coreference and discourse relation parsing extending sentence-level CAMR.
- It lists data size and release details as forthcoming / TBD. Mark `ACCESS_PENDING`; do not assume the corpus is already downloadable or redistributable.
- Value: cross-sentence coreference, zero anaphora, discourse relations and nested discourse structures.

### Factivity, pragmatics and dialogue

**FIE2025 — Chinese Factivity Inference Evaluation**
- ACL Anthology: https://aclanthology.org/2025.ccl-2.20/
- Source-reported: about 3,000 expert-linguist-labeled items; 845 manually created and 2,143 selected from existing corpora.
- Evaluates whether propositions embedded under predicates are treated as veridical, non-veridical or otherwise context-dependent.
- Dataset access and reuse terms: verify with official Tianchi / organizers. The paper is not itself a dataset license.
- Value: factivity, predicate classes, context and speaker commitment.

**CHILDES Mandarin corpora**
- Official index: https://talkbank.org/childes/access/Chinese/
- Includes Mandarin and Cantonese subcorpora, with longitudinal, play, narrative, book-reading and family interaction data.
- A recent corpus-based study used 14 Mandarin corpora involving 1,168 children and 1,884,676 character tokens of child-directed speech. Treat these as study-derived counts, not a single official CHILDES release count.
- Access: transcripts generally require TalkBank registration; some media require controlled access. Data use requires corpus-specific citation and acknowledgement.
- TalkBank states data are shared under CC BY-NC-SA 4.0. Preserve each corpus citation and terms.
- Value: developmental and interactional language input, not a gold grammar annotation set.

**NaturalConv**
- Official: https://github.com/naturalconv/NaturalConvDataSet
- Source-reported: 19,919 dialogs, about 400k utterances and 6,500 grounding documents.
- Multi-turn topic-driven Chinese conversations grounded in news articles.
- Dataset is non-commercial only; the dataset ZIP contains its own terms. Read and preserve those exact terms before use. Do not redistribute documents or derived materials unless expressly permitted.
- Value: dialogue context, topic continuity and knowledge-grounded conversation.

## P1 — useful learner / domain / speech resources

**Chinese Grammatical Error Diagnosis (CGED)**
- Official repository: https://github.com/blcuicall/cged_datasets
- Covers multiple years of Chinese learner error diagnosis.
- License: CC BY-NC-ND 4.0 according to the repository README.
- Use only for non-commercial research and within the no-derivatives condition. Keep source records unchanged; do not publish adapted versions. Treat learner errors as learner-language evidence, not native grammar gold.

**KdConv**
- Official: https://github.com/thu-coai/KdConv
- Chinese multi-domain knowledge-driven multi-turn dialogue corpus; repository is archived.
- Repository code has an Apache-2.0 license, but separately verify data rights, third-party knowledge graph terms and redistribution conditions. Do not assume code license covers all dialogue data.

**MagicData-RAMC**
- Official corpus listing: https://www.openslr.org/123/
- Source-reported: 180 hours of Mandarin spontaneous conversational speech from 663 speakers, with manually annotated and proofread transcripts.
- License: CC BY-NC-ND 4.0.
- Optional spoken-language extension; do not create or redistribute modified audio/transcript derivatives without rights review.

## P2 — theory and later expansion

- CCG / CCGbank, HPSG, LFG, TAG, Dynamic Syntax / DS-TTR, Construction Grammar and compositional semantics references.
- More Chinese dialogue-act and discourse corpora.
- Classical Chinese corpora (separate language profile).
- Cantonese, Taiwanese Mandarin and regional varieties (separate language profiles).
- Domain-specific language resources after the core Mandarin foundation is stable.

## Acquisition rules

1. Official sources only; no unauthorized mirrors.
2. Record code, data, model, corpus text and annotation rights separately.
3. Record exact source version, release date, retrieval date and SHA-256.
4. A public GitHub repository does not imply the raw dataset is open.
5. Non-commercial permission does not automatically permit public redistribution.
6. No data is to be uploaded to GitHub until its specific raw and derived redistribution rights are confirmed.
7. When a resource is unavailable, preserve its status as `ACCESS_PENDING` and continue other work.
