"""Build the SR02 lexical discovery catalog from official reviews and audit receipts.

Codex, 2026-12-01. Keep word lists, copyrighted context and source archives outside Git.
"""
from argparse import ArgumentParser
from pathlib import Path
import json

ANTHOLOGY = "https://aclanthology.org/"
HF = "https://huggingface.co/datasets/"
PKU = "https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/"
PKU_ROUTE = "Use the official Dataverse Contact button and give the DOI, version, intended noncommercial repository uses and exact corpus/export scope. Obtain written permission for local project use and for any proposed derivative publication before retrieval."
XMU_HOME = "https://nclds.xmu.edu.cn/default"
XMU_ROUTE = "Contact the provider using the official XMU center contact directory linked in this resource record. Specify requested release and export fields, and ask separately about local academic use, annotation-only exports, upstream restrictions and open-derived release."
PERSONAL = "PKU Dataverse file access terms: personal academic use only, cite the provider. No all/partial publication, third-party transfer, or slightly modified redistribution."
NO_CLEARANCE = "No public redistribution clearance established. This catalog carries aggregate metadata only."


def rights(code, data, annotation, raw=NO_CLEARANCE, derived=NO_CLEARANCE, **scope):
    return {
        "code_license": code, "data_license": data, "annotation_license": annotation,
        "redistribution_raw": raw, "redistribution_derived": derived, **scope,
    }


def record(resource_id, title, kind, url, profiles, reported, fields, quality,
           terms, access, rights_status, decision, notes, **extra):
    return {
        "resource_id": resource_id, "title": title, "resource_type": kind, "official_url": url,
        "language_profiles": profiles, "reported_scope": reported, "annotation_focus": fields,
        "annotation_quality": quality, "rights": terms, "access_status": access,
        "rights_status": rights_status, "local_status": "NOT_PRESENT", "decision": decision,
        "actual_local_scope": {"payload_file_count": 0, "record_count": None}, "notes": notes,
        "files": [], "overlap": ["Not quantified without a rights-cleared local payload."], **extra,
    }


def pku_record(resource_id, title, kind, doi, version, scope, fields, quality, notes, personal=True):
    return record(
        resource_id, title, kind, PKU + doi, ["Modern Mandarin Chinese"], scope, fields, quality,
        rights(None, PERSONAL if personal else None, PERSONAL if personal else None,
               access_agreement=PERSONAL if personal else None,
               source_terms_urls=[PKU + doi, "https://opendata.pku.edu.cn/dataverse/clkb"]),
        "REQUEST_PERMISSION", "PERSONAL_ACADEMIC_ONLY" if personal else "UNKNOWN", "P1_REQUEST",
        [PKU_ROUTE, *notes], organization="Peking University CLKB", version=version,
        doi_or_catalog_id="10.18170/DVN/" + doi,
    )


def reviewed_records():
    return [
        record("MICLS", "MiCLS / MorBERT public Chinese WSD resource", "WSD_CORPUS", HF + "wyy209/MiCLS",
               ["Modern written Mandarin, chiefly simplified"],
               {"paper_full_positive_entries": 174433, "paper_full_senses": 42879, "paper_full_words": 36057,
                "card_public_context_sense_entries": 80089, "card_public_senses": 18832, "card_public_words": 15000,
                "card_morpheme_rows": 7930, "card_morpheme_character_scope": 3000,
                "card_word_inventory_rows": 20492, "card_oov_examples": 173, "card_oov_words": 147},
               ["context/definition pair", "candidate truth label", "morpheme definition", "morphological formation",
                "out-of-vocabulary target sentences"],
               {"method": "Grouped and revised dictionary senses; model-assisted labeling with expert review of a lower-confidence subset",
                "checked_subset_agreement_reported_pct": 94.30,
                "limitation": "Checked subset agreement does not describe all labels; candidate triples and contexts are distinct count units."},
               rights(None, "Author-distributed public subset has MIT metadata; source dictionaries/texts have separate rights.",
                      "MIT label on released curated dataset only", model_license=None,
                      source_text_copyright="CCD (《现代汉语词典》) sense definitions were condensed/revised. Earlier FiCLS, People's Daily and Zaojv contexts are source layers, whose rights are not established by the MiCLS MIT label.",
                      source_terms_urls=[HF + "wyy209/MiCLS", ANTHOLOGY + "2024.acl-long.819/"]),
               "DOWNLOAD_NOW", "CLEAR_FOR_LOCAL_RESEARCH", "P0_ACQUIRE",
               ["Acquired official author-published curated public files for local noncommercial audit; model checkpoints and underlying lexicon editions not acquired.",
                "Correct ACL paper ID is 2024.acl-long.819. Card counts and file-level counts retain their original units separately.",
                "OOV.tsv has target and context without gold labels; all 173 contexts contain a fullwidth replacement mark (U+FF5E) and none contains the literal target. Exact native-context matching understates possible OOV overlap.",
                "Avoid a held-out split claim until the 18 observed exact target+context repeats across splits have been handled."],
               doi_or_catalog_id="10.18653/v1/2024.acl-long.819", version="dc4713c88a89d5c8c63d4ef104421047ffabb2b5",
               authors=["Yue Wang", "Qiliang Liang", "Yaqi Yin", "Hansi Wang", "Yang Liu"]),
        record("SUDA-WSD", "Modern Chinese Word Sense Annotated Dataset", "WSD_CORPUS",
               "https://github.com/SUDA-LA/Modern-Chinese-Word-Sense-Annotated-dataset", ["Modern Mandarin Chinese"],
               {"dictionary_target_words": 1083, "dataset1_contexts_approx": 20000},
               ["sense inventory", "context", "multi-annotator WSD", "single/multiple-sense partitions"],
               {"method": "Author paper reports multiple annotators and expert review from two online dictionaries and web/specialized corpora.",
                "limitation": "No independent data-row or annotation-guideline audit under unresolved rights."},
               rights("Vendored GlossBERT/ESC licenses concern those code components only.", None, None,
                      source_text_copyright="Rights for two network dictionaries, web data and specialist corpora unverified.",
                      source_terms_urls=[ANTHOLOGY + "2023.ccl-1.4/"]),
               "RIGHTS_UNKNOWN", "UNKNOWN", "P1_REQUEST",
               ["Official Git tree confirms candidate release files (Chinese_wsd_final.json, single/multi-sense JSON and Dataset_ALL split files) and no root data license.",
                "Contact corresponding author through the author publication and official Soochow University directory with a request for data/annotation licenses, source dictionary and corpus provenance, split lineage, adjudication and guidelines; no account needed to see repo metadata."],
               organization="Soochow University", doi_or_catalog_id="ACL 2023.ccl-1.4", version="5864a2b1c87b544f64d3391365a670340c0b8ca4",
               authors=["Fukang Yan", "Yue Zhang", "Zhenghua Li"]),
        record("LOPENTU-CWN-SEMCOR", "Chinese Wordnet SemCor", "WSD_CORPUS", HF + "lopentu/Chinese-Wordnet-SemCor",
               ["Taiwan Mandarin, traditional Chinese"], {"original_contexts": 28836, "high_polysemy_target_words": 113,
               "reported_flattened_train_pairs": 284060, "reported_flattened_test_pairs": 95410},
               ["CWN 2.0 sense IDs", "candidate pair", "target span", "ground-truth sense"],
               {"method": "Six Mandarin native speakers with linguistics backgrounds; gold sense annotation then flattened to one candidate per row.",
                "limitation": "Highly polysemous subset; number of pairs cannot be compared with number of unique examples."},
               rights(None, "Author card MIT; downstream grant for original Academia Sinica Balanced Corpus excerpts not established.",
                      "MIT label on card; CWN definitions and ASBC sentence excerpts require separate source scope verification.",
                      access_agreement="The official ACLCLP Sinica Corpus source agreement restricts research to academic/nonprofit use and prohibits any part being transferred to third parties.",
                      source_terms_urls=[HF + "lopentu/Chinese-Wordnet-SemCor", "https://www.aclclp.org.tw/doc/asbc_agr_e.pdf",
                                         "https://arxiv.org/abs/2401.09758", "https://lope.linguistics.ntu.edu.tw/projects/chinese-wordnet-semcor/"]),
               "RIGHTS_UNKNOWN", "UNKNOWN", "P1_REQUEST",
               ["Author HF files publicly listed and ungated; the license tag is not evidence that the paper or authors obtained a separate grant for original ASBC excerpts.",
                "Request written confirmation from NTU LOPE and Academia Sinica/ACLCLP of permitted passage excerpts, context-only research rights and annotation-only or excerpt-redacted forms before acquiring the corpus.",
                "CWN 2.0 IDs, wordforms and script variants can eventually be crosswalked to the local WordNet/HowNet without collapsing distinct senses."],
               organization="National Taiwan University LOPE Laboratory", version="65d08163152c87d707feefaade195d71f751d9b1",
               doi_or_catalog_id="10.48550/arXiv.2401.09758",
               authors=["Shu-Kai Hsieh", "Yu-Hsiang Tseng", "Hsin-Yu Chou", "Ching-Wen Yang", "Yu-Yun Chang"]),
        record("XMU-WSD-RULES", "厦门大学现代汉语词义标注规则库（全量）", "GRAMMAR_KB", "https://nclds.xmu.edu.cn/dpw",
               ["Modern standard Mandarin"], {"high_frequency_disyllabic_polysemous_target_words": 3775},
               ["sense distinctions", "collocations", "semantic classes", "grammatical valency"],
               {"method": "XMU describes combining distributional information, semantic classification and grammatical information from PKU."},
               rights(None, None, None, source_terms_urls=[XMU_HOME]), "REQUEST_PERMISSION", "UNKNOWN", "P1_REQUEST",
               [XMU_ROUTE, "Ask for a full rule export, schema, dictionary release/version and data terms for grammar information inherited from PKU."],
               organization="Xiamen University 国家语言资源监测与研究教育教材中心"),
        record("XMU-WSD-VALIDATION", "厦门大学词义标注规则验证语料（全量）", "WSD_CORPUS", XMU_HOME,
               ["Modern standard Mandarin"], {"target_words": 3775, "review_contexts_per_word_min_reported": 100,
               "review_contexts_per_word_max_reported": 240},
               ["annotated context", "sense label", "validation of ambiguity rules"],
               {"method": "Reported randomly sampled contexts then manual annotation",
                "limitation": "Full dataset item count and per-annotator agreement unverified."},
               rights(None, None, None, source_terms_urls=[XMU_HOME]), "REQUEST_PERMISSION", "UNKNOWN", "P1_REQUEST",
               [XMU_ROUTE, "Request full contexts, sense IDs, document/source and sampling provenance, annotator handbook and split policy."],
               organization="Xiamen University 国家语言资源监测与研究教育教材中心"),
        record("XMU-WSD-WEB-PREVIEW", "厦门大学词义标注规则与验证语料（网页预览）", "WSD_CORPUS",
               "https://nclds.xmu.edu.cn/dpw", ["Modern standard Mandarin"], {"max_previews_per_sense_reported": 20},
               ["interactive sense-rule and example lookup"], {"method": "Restricted preview of XMU rule and validation assets."},
               rights(None, None, None, source_terms_urls=[XMU_HOME]), "SEARCH_ONLY", "UNKNOWN", "P2_MONITOR",
               ["Use the center's ordinary single-word search for source checks. No evidence for an authorized programmatic export or public reproduction."],
               organization="Xiamen University 国家语言资源监测与研究教育教材中心"),
        record("XMU-SCHOOL-VOCAB", "义务教育常用词表（草案）与义类表", "LEXICON", XMU_HOME, ["Modern standard Mandarin"],
               {"alphabetical_headwords": 15114, "sense_classified_items": 17092, "levels": 4,
                "linked_classified_dictionary_words_reported": 83000},
               ["school grade", "part of speech", "pronunciation", "semantic class", "sense-specific grading"],
               {"method": "Educationally motivated, expert-compiled; crosswalk to 现代汉语分类词典 and manual filtering."},
               rights(None, None, None, source_terms_urls=[XMU_HOME]), "SEARCH_ONLY", "UNKNOWN", "P2_MONITOR",
               [XMU_ROUTE, "Ask for the published or approved version, grading methodology and open release scope for the classification codes."],
               organization="Xiamen University 国家语言资源监测与研究教育教材中心"),
        record("XMU-MODERN-CORPUS", "厦门大学现代汉语语料库", "TREEBANK", XMU_HOME,
               ["Modern Mandarin literature/news/web/blog/magazine and spoken materials"],
               {"word_records_reported_including_punctuation": 107202650, "characters_reported": 174426634},
               ["context search", "segmentation", "part of speech"],
               {"method": "Official service reports automatically segmented and tagged source texts of multiple genres.",
                "limitation": "Published overall size does not give gold annotation counts; possible shared source families need document provenance."},
               rights(None, None, None, source_terms_urls=[XMU_HOME]), "SEARCH_ONLY", "UNKNOWN", "P2_MONITOR",
               [XMU_ROUTE, "Ask for a source inventory, domains and years, tagger version and registered research retrieval/evaluation permissions."],
               organization="Xiamen University 国家语言资源监测与研究教育教材中心"),
        pku_record("PKU-PHRASE-SAMPLE", "北京大学汉语短语结构规则库（样例）", "GRAMMAR_KB", "NPDNSO", "V1",
                   {"sample_adjectival_rules": 160, "sample_numeral_rules": 184, "sample_other_rules": 100,
                    "sample_total_before_deduplication": 444, "sample_distinct_reported": 335,
                    "public_catalog_listed_files": 3, "restricted_rule_payloads": 1},
                   ["CFG", "phrase class", "rule slots", "markup principles and statement"],
                   {"method": "Official catalog has annotation principles and statements; source duplicate rule count supplied by depositor."},
                   ["Catalog description advertises free use after login. Signature evidence is the Terms tab: dataset-level CC0 waiver coexists with personal-academic terms for the restricted MDB.",
                    "The account-backed file Request Access flow is disabled on the public terms page; contact the depositor about sample-only entitlement and updated project-use terms."], True),
        pku_record("PKU-PHRASE-FULL", "北京大学汉语短语结构规则库（全量请求）", "GRAMMAR_KB", "NPDNSO", "V1 catalog",
                   {"complete_rules_reported": 676}, ["full CFG rule sets", "subcategorization and phrase composition"],
                   {"method": "PKU comprehensive language knowledge base grammar rules.",
                    "limitation": "No full payload exposed by the sample deposit."},
                   ["Ask Yu Shiwen/CLKB for full repository version, schema, change log and access separate from the sample Terms."], False),
        pku_record("PKU-GRAMMAR-INFO", "现代汉语语法信息词典（Dataverse 样例）", "GRAMMAR_KB", "EDQWIL", "V3",
                   {"words_reported": 80000, "grammatical_attributes_reported": 3600000, "restricted_files_listed": 2},
                   ["syntactic features", "lexical class", "subcategorization", "grammatical attributes"],
                   {"method": "Curated dictionary from PKU CLKB; substantial coverage but no independently verified dictionary accuracy.",
                    "limitation": "Aggregate quantities are full scope, not file sample rows."},
                   ["Dataset Terms and restricted file Terms both give personal-use restrictions; online Request Access is disabled.",
                    "Ask Yu Shiwen/Zhu Xuefeng for sample rights and limits. Catalog current V3 while its citation template still says V2."], True),
        pku_record("PKU-GRAMMAR-INFO-FULL", "现代汉语语法信息词典（全量请求）", "GRAMMAR_KB", "EDQWIL", "V3 catalog",
                   {"words_reported": 80000, "grammatical_attributes_reported": 3600000},
                   ["full lexical feature bundles", "valency", "word classes and distributional constraints"],
                   {"method": "Curated dictionary as described by PKU; deposit does not supply complete file/export evidence."},
                   ["Request complete data, metadata and applicable rights separately from the restricted sample. Share DOI only until authority permits the actual required use."], True),
        pku_record("PKU-MULTILEVEL", "现代汉语多级加工语料库（样例与全量请求）", "TREEBANK", "SEYRX5", "V1",
                   {"dataverse_basic_processing_words": 52000000, "dataverse_same_form_annotation_words": 28000000,
                    "dataverse_parallel_structure_annotation_words": 560000, "overview_basic_processing_character_count": 52000000,
                    "overview_same_form_character_count": 28000000, "catalog_files": 8, "restricted_files": 3},
                   ["segmentation/POS", "same-form annotation", "parallel structures", "named entities"],
                   {"method": "Legacy multi-layer corpus with differing processing depths; source includes People's Daily.",
                    "scope_uncertainty": "Dataverse reports words; the English project overview reports characters for the big layers."},
                   ["Separate file-level restricted terms apply to payload despite catalog CC0 label. Request sample and complete tiers separately.",
                    "Ask for years, original document IDs, annotation revision chronology and exact count units for each layer.",
                    "Potential news-source overlap is not a sentence-level result. See https://eecs.pku.edu.cn/en/info/1041/1077.htm."], True),
        pku_record("PKU-MULTILINGUAL-CONCEPT", "多语概念词典（样例与全量请求）", "LEXICON", "JAU6RB", "V2",
                   {"concepts_approx": 100000, "noun_concepts_reported": 66025, "verb_concepts_reported": 12127,
                    "adjective_concepts_reported": 17915, "adverb_concepts_reported": 3575,
                    "japanese_mappings_reported": 8400, "korean_mappings_reported": 9700},
                   ["concept IDs", "Chinese/English mapping", "Japanese/Korean partial mapping", "synsets"],
                   {"method": "Mapped from Princeton WordNet 1.6 and reviewed by experts.", "limitation": "Legacy WordNet versions require explicit sense-ID compatibility mapping."},
                   ["Ask for both MDB sample and complete package, exact file version and annotation-tier publication rights.",
                    "Dataverse CConceptD is distinct from MiCLS CCD; crosswalk at the synset level before counting overlap."], True),
        pku_record("PKU-DOMAIN-TERMINOLOGY", "多领域英汉术语词典（样例与全量请求）", "LEXICON", "PUDSHB", "V1",
                   {"chinese_description_terms_approx": 350000, "different_english_description_terms": 35000000,
                    "restricted_sample_payloads_listed": 4, "public_documentation_listed": 2},
                   ["domain labels", "technical English–Chinese term pairs"], {"method": "Curated multilingual terminology.",
                    "scope_uncertainty": "Chinese and English institutional descriptions disagree by two orders of magnitude."},
                   ["Ask Sui Zhifang/CLKB to reconcile the bilingual catalog counts, confirm domains and which archives are sample/full releases, and confirm file-specific licensing."], True),
        record("PKU-CLKB-COMMON", "CLKB common project materials", "PAPER", PKU + "XR0STB", ["Modern Mandarin Chinese"],
               {"deposit_subject": "project records/documentation"}, ["project background", "deliverable lineage"],
               {"method": "Administrative deposit, no indexed linguistic annotation units evidenced."},
               rights(None, "Catalog CC0 waiver", None, source_terms_urls=[PKU + "XR0STB"]),
               "SEARCH_ONLY", "UNKNOWN", "P2_MONITOR", ["Useful for provenance, excluded from linguistic payload totals."],
               organization="Peking University CLKB", version="V1", doi_or_catalog_id="10.18170/DVN/XR0STB"),
        record("PKU-CCL2026", "北京大学 CCL2026 中文语料库", "LEARNER_CORPUS", "https://cclcorpus.pku.edu.cn/",
               ["Modern Mandarin", "Classical Chinese", "learner Chinese and corrected texts"],
               {"total_characters_reported": 14200000000, "learner_corrected_characters_approx": 2590000,
                "online_since": "2026-05", "announcement": "2026-10-22"},
               ["context retrieval", "genre and era", "parallel learner/original-corrected documents"],
               {"method": "PKU academic search service with multiple genre/time subsets.",
                "limitation": "Counts from announcement; overlap, records and annotation quality not validated from searchable snippets."},
               rights(None, None, None, source_terms_urls=["https://ccl.pku.edu.cn/news/535/detail", "https://cclcorpus.pku.edu.cn/"]),
               "SEARCH_ONLY", "UNKNOWN", "P1_REQUEST",
               ["Use the current official query portal. Ask Beijing University Center for Chinese Linguistics via its official website https://ccl.pku.edu.cn/ for documented API, batch export, cache limits, citation and learner/corrected data access with exact permissions.",
                "No published bulk redistribution license verified. Do not infer it from institutional statements that search access is public."],
               organization="Peking University Center for Chinese Linguistics", version="CCL2026"),
        record("THUOCL", "清华大学开放中文词库 THUOCL", "LEXICON", "https://github.com/thunlp/THUOCL",
               ["Modern Mandarin, domain-specific lexemes and selected poetry terms"], {"published_domain_lists": 11},
               ["domain term list", "wordform", "domain document-frequency-related field"],
               {"method": "Domain-source statistics combined with repeated manual filtering as described in the official README.",
                "limitation": "No standalone lemma-sense/POS gold or independent agreement estimate. Four accepted term rows have a noninteger second field."},
               rights("Not applicable: pinned archive has lexicon and documentation, no runtime algorithm.",
                      "MIT in the official data repository; README explicitly allows academic/commercial use with attribution.",
                      "MIT on included domain term lists", "MIT notice travels with any redistribution; corpus source texts are absent.",
                      "Keep MIT copyright/license for substantial verbatim portions. Underlying commercial web text rights remain separate.",
                      source_terms_urls=["https://github.com/thunlp/THUOCL/blob/a30ce79d895d01ab5132a5c74c29703ff7efb4cc/LICENSE"]),
               "DOWNLOAD_NOW", "CLEAR_FOR_PUBLIC_REUSE", "P0_ACQUIRE",
               ["Strong domain-form expansion source. File inventory, format exceptions and actual unique exact forms recorded in this run.",
                "Shared forms with COW/HowNet do not prove duplicate annotations; THUOCL contributes domain memberships, where verified."],
               organization="Tsinghua University Natural Language Processing Group", version="a30ce79d895d01ab5132a5c74c29703ff7efb4cc"),
        record("CLD-2.1", "Chinese Lexical Database v2.1", "LEXICON", "https://www.chineselexicaldatabase.com/download.php",
               ["Modern Chinese written forms"], {"declared_rows": 48644, "declared_columns": 269, "declared_rectangular_cells": 13085236},
               ["orthography", "morphological structure", "morpheme/word frequency", "phonology", "neighborhood density", "lexical norms"],
               {"method": "Peer-reviewed lexical measures; heterogeneous numerical variables, not gold word sense or context annotation.",
                "limitation": "Cell count is rectangular table size; it does not count nonempty or distinct facts."},
               rights(None, "Version 2.1 author report states GNU General Public License, version/options not stated in the inspected archive.",
                      "No separate annotation license located; lexical variables distributed with database.",
                      "Author GPL family statement supports local research. Confirm exact GPL version and notice before reissuing.",
                      "Keep source/attribution and resolve the GPL version before redistribution of substantial derived extract.",
                      source_terms_urls=["https://www.chineselexicaldatabase.com/download.php",
                                         "https://publikationen.uni-tuebingen.de/xmlui/bitstream/handle/10900/79801/CLD2.1.pdf?sequence=1&isAllowed=y"]),
               "DOWNLOAD_NOW", "CLEAR_FOR_LOCAL_RESEARCH", "P0_ACQUIRE",
               ["Downloaded official author's .csv.zip link. GNU GPL is stated in author documentation; no LICENSE member in the downloaded ZIP.",
                "Folds together corpus-derived counts and other lexical variables; retain per-variable provenance for future use."],
               doi_or_catalog_id="10.3758/s13428-018-1038-3", version="2.1"),
        record("MCL-WIC", "SemEval-2021 Task 2 MCL-WiC", "WSD_CORPUS", "https://github.com/SapienzaNLP/mcl-wic",
               ["Mandarin, English, Arabic, French, Russian"], {"chinese_zh_zh_dev_pairs": 1000,
                "chinese_zh_zh_test_pairs": 1000, "chinese_en_zh_test_pairs": 1000},
               ["same/different sense pair", "lemma/POS", "context character offsets", "cross-lingual alignment"],
               {"method": "Manual task creation; article reports eight proficient trained annotators across languages.",
                "limitation": "Pair labels do not assign canonical sense IDs; test gold is a separate author release."},
               rights("Author deposit is a task data and results release; no executable parser acquired.",
                      "CC BY-NC 4.0; official archive includes the license.", "CC BY-NC 4.0 for benchmark labels.",
                      "Noncommercial conditions and attribution apply; underlying quoted texts require their own compatibility check.",
                      "Noncommercial use only under release terms, with source/underlying text notices and attribution.",
                      source_text_copyright="UN Parallel Corpus and Wikipedia cited as text sources. BabelNet supplied the targets.",
                      source_terms_urls=["https://github.com/SapienzaNLP/mcl-wic", ANTHOLOGY + "2021.semeval-1.3/"]),
               "DOWNLOAD_NOW", "NONCOMMERCIAL_ONLY", "P0_ACQUIRE",
               ["Downloaded the pinned data archive and its separate test-gold archive. Official archive includes all supported languages; comparisons use Chinese contexts only.",
                "Chinese target offsets match the declared lemma in all measured zh-zh occurrences; en-zh deliberately uses English lemma and needs a range-aware resolver for Chinese term projection."],
               authors=["Federico Martelli", "Najla Kalach", "Gabriele Tola", "Roberto Navigli"],
               doi_or_catalog_id="10.18653/v1/2021.semeval-1.3", version="30d05d85a9902081bec8ca2eb2ba552e7570b1e7"),
        record("CHNLS", "Chinese Lexical Substitution dataset", "WSD_CORPUS", "https://github.com/KpKqwq/CHLS",
               ["Modern Mandarin news, fiction and Wikipedia"], {"contexts_reported": 33695, "substitutes_reported": 144708},
               ["contextual lexical substitution", "multiple approved alternatives", "target lexeme"],
               {"method": "Automatically proposed substitutions followed by human acceptability judgments and supplementation.",
                "limitation": "Report counts examples/candidates, does not assert stable dictionary sense IDs."},
               rights("Vendored Transformers license is scoped to that code.", None, None,
                      source_text_copyright="News, novel and Wikipedia source licenses must be separated.",
                      source_terms_urls=[ANTHOLOGY + "2023.emnlp-main.3/", "https://github.com/KpKqwq/CHLS"]),
               "RIGHTS_UNKNOWN", "UNKNOWN", "P1_REQUEST",
               ["Use the ACL paper's corresponding author contact and author repository to request explicit data/annotation licenses, split provenance and source-wise downstream permissions."],
               doi_or_catalog_id="10.18653/v1/2023.emnlp-main.3"),
        record("LDC-CHINESE-COGBANK", "Chinese CogBank", "LEXICON", "https://catalog.ldc.upenn.edu/LDC2020T01",
               ["Mandarin Chinese web"], {"word_property_pairs": 232497, "words": 83104, "properties": 100195},
               ["word/property association", "frequency", "metaphor and salience candidates"],
               {"method": "Author catalog reports manual checking after web collection.",
                "limitation": "Association frequency does not establish fact truth, semantic type or grammatical valency."},
               rights(None, "LDC registered-user license with member/non-member terms.", "Included in LDC corpus terms.",
                      access_agreement="Official LDC catalog account/subscription route and user agreement; fees check upon login.",
                      source_terms_urls=["https://catalog.ldc.upenn.edu/LDC2020T01"]),
               "REQUEST_PERMISSION", "RESTRICTED_AGREEMENT", "P1_REQUEST",
               ["Institution checks membership or discounted research access; obtain catalog agreement and verify permitted derivative/public scope. No account registration, agreement acceptance or purchase performed."],
               authors=["Bin Li", "Siqi Yin", "Jie Xu", "Li Song", "Minxuan Feng"], doi_or_catalog_id="10.35111/w8tv-1e21 | LDC2020T01",
               version="2020-02-17"),
    ]


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path, payload):
    with path.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)
        file.write("\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--operations", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    args = parser.parse_args()
    scopes = load_json(args.operations / "lexical_scopes.json")
    network_logs = [load_json(args.operations / name) for name in (
        "lexical_acquisition.json", "lexical_acquisition_test_gold.json",
    )]
    records = reviewed_records()
    receipts = []
    for item in records:
        name = item["resource_id"]
        observed = {}
        downloaded_at = []
        for log in network_logs:
            for line in log["results"]:
                if line["source"] == name and line["status"] == "DOWNLOADED":
                    observed[line["file"]] = line
                    downloaded_at.append(log["utc"])
        if name in scopes:
            if not observed:
                raise ValueError(f"{name} scope has no acquisition receipt")
            item["retrieved_at"] = max(downloaded_at)
            item["local_status"] = "PRESENT_HASH_VERIFIED"
            item["local_path"] = f"private/downloads/{name}"
            item["files"] = [
                {"path": f"private/downloads/{name}/{filename}", "bytes": line["bytes"], "sha256": line["sha256"]}
                for filename, line in observed.items()
            ]
            item["actual_local_scope"] = {
                "physical_files": len(observed), "physical_bytes": sum(x["bytes"] for x in observed.values()), **scopes[name],
            }
            item["overlap"] = [
                f"Private candidate comparison input: private/overlap/{name}.jsonl.",
                "Use the project comparison report for measured baselines. Surface matches are not semantic or annotation-equivalence decisions.",
            ]
        receipts.append({
            "resource_id": name, "official_url": item["official_url"], "access_status": item["access_status"],
            "retrieval_time": item.get("retrieved_at", "2026-12-01 (catalog audit date, no payload retrieval)"),
            "result": "DOWNLOADED" if observed else ("NOT_ATTEMPTED" if item["access_status"] == "SEARCH_ONLY" else "BLOCKED"),
            "files": item["files"],
            "command_or_route": " | ".join(line["source_url"] for line in observed.values()) if observed else item["notes"][0],
            "error": None if observed else f"Data not retrieved: {item['access_status']}.",
            "rights_note": str(item["rights"].get("data_license") or "No applicable data license established."),
        })
    for filename, payload in (("records-lexical.json", records), ("receipts-lexical.json", receipts)):
        dump_json(args.metadata / filename, payload)


if __name__ == "__main__":
    main()
