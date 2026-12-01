"""Official access decisions and immutable UD source pins. Codex, 2026-12-01."""

AUDIT_DATE = "2026-12-01"
UD_RELEASE = "2026-11-15"
UD = {
    "UD-GSDSIMP": ("Chinese-GSDSimp", "9cec74a70258bd354327d40a8e9837d942d88f85", "zh-Hans",
                   "zh_gsdsimp", "CC BY-SA 4.0", "wiki", "Peng Qi and Koichi Yasuoka; UD Chinese GSD contributors",
                   "Simplified using OpenCC with manual corrections. Program-assigned lemmas have only partial review."),
    "UD-CHINESE-BEGINNER": ("Chinese-Beginner", "1897cec0077a0a8cd20beec73a456c6ee92f4722", "zh-Hans-pedagogical",
                            "zh_beginner", "CC BY-NC-SA 3.0", "grammar reference", "UD Chinese-Beginner contributors and Chinese Grammar Wiki",
                            "Pedagogical examples, not learner production. Manual mSUD underlying the released UD conversion."),
    "UD-CHINESE-HK": ("Chinese-HK", "72dbb27668c13daa1fb456a14af823d445dc4c3a", "zh-Hant-HK",
                      "zh_hk", "CC BY-SA 4.0", "film subtitles and legislative proceedings", "Herman H. M. Leung and Tak-sum Wong et al.",
                      "Traditional Chinese paired with Cantonese-HK. Genre is mixed spoken register and subtitles."),
    "UD-YUE-HK": ("Cantonese-HK", "2704e22cadefe2d16968685b8c7d727e312ee14b", "yue-Hant-HK",
                  "yue_hk", "CC BY-SA 4.0", "film transcripts and legislative proceedings", "Tak-sum Wong and Herman H. M. Leung et al.",
                  "Cantonese paired with Chinese-HK. Programmatic lemmas are not uniformly manually checked."),
    "UD-CHINESE-CFL": ("Chinese-CFL", "ad71b068e4581343dab897ef2d54abf102580897", "zh-Hans-learner",
                       "zh_cfl", "CC BY-SA 4.0", "learner essays", "Keying Li, Herman Leung and John Lee",
                       "Learner Mandarin, not native-speaker gold. Only official root release CoNLL-U used; not-to-release files excluded."),
}
UD_FROZEN_SHA = "7b61ed473f963e911788efdf1f478154bc1053e4"
CFN_URL = "https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing/tree/17c1a668e180c18a0be95ee331a292fd0ffd9899"
MANIFEST_FOUNDATION_SHA = "cb84ff1b5bcf2a16b36fc1c6dfd556a31c8802ce"


def rights(raw=None, ann=None, code=None, access=None, attribution=(), restricted=False):
    status = "PROHIBITED_OR_CONTROLLED" if restricted else "NOT_APPROVED_FOR_PROJECT_REDISTRIBUTION"
    return {"code_license": code, "raw_data_license": raw, "annotation_license": ann,
            "model_license": None, "access_agreement": access, "attribution": list(attribution),
            "redistribution_raw": status, "redistribution_derived": status}


def source(identifier, title, kind, url, version, profiles, units, status, policy,
           limit, published=None, reported=None, canonical=None, genres=(), scheme=None,
           authors=(), guidelines="UNKNOWN", independence="UNKNOWN", process=None):
    return {
        "source_id": identifier, "title": title, "source_type": kind, "official_url": url,
        "version": version, "release_date": published, "retrieved_at": None, "doi_or_catalog_id": canonical,
        "language_profiles": list(profiles), "genres": list(genres), "annotation_units": list(units),
        "annotation_scheme": scheme, "authors": list(authors), "retrieval_status": status, "rights": policy,
        "quality_profile": {"provenance": "OFFICIAL_PRIMARY_METADATA", "authority": "PUBLISHER_OR_MAINTAINER",
                            "guideline_clarity": guidelines, "annotator_independence": "UNKNOWN", "agreement": "UNKNOWN",
                            "adjudication": "UNKNOWN", "coverage": ", ".join(units), "reproducibility": "METADATA_ONLY",
                            "source_independence": independence},
        "known_limitations": [limit], "reported_counts": reported or {}, "local_counts": {}, "files": [],
        "annotator_process": process or {},
    }


def ud_source(identifier, historical=False):
    name, sha, profile, page, licence, genre, authors, limit = UD[identifier]
    split = "r2.17" if historical else "r2.19"
    record = source(identifier + ("-R2.17" if historical else ""), f"UD {name} {split}", "TREEBANK",
                    f"https://universaldependencies.org/treebanks/{page}/", split, [profile],
                    ["token", "POS", "morphology", "dependency"], "LOCAL_EXISTING" if historical else "OPEN",
                    rights(raw=licence if name == "Chinese-Beginner" else None, ann=licence, attribution=[authors],
                           access="Exact treebank LICENSE.txt; this release keeps original text and derivatives local."),
                    limit, published="2025-11-15" if historical else UD_RELEASE,
                    reported={"sentences": 4997, "word_tokens": 123289} if name == "Chinese-GSDSimp" else
                    {"manually_annotated_as_of_2023-10-12": 2295, "prospective_sentences_approx": 4300}
                    if name == "Chinese-Beginner" else {}, genres=[genre], scheme="UD-v2",
                    authors=[authors], guidelines="PUBLIC_UD_AND_TREEBANK_README",
                    independence=("PARALLEL_HK" if name.endswith("-HK") else "DERIVED_GSD_TRADITIONAL"
                                  if name == "Chinese-GSDSimp" else "UNKNOWN"),
                    process={"maintainer_description": limit})
    if name != "Chinese-Beginner":
        record["known_limitations"].append("Treebank annotation license does not establish all underlying text rights.")
    record["quality_profile"]["commit"] = UD_FROZEN_SHA if historical else sha
    return record


def official_sources():
    ldc = rights(access="LDC User Agreement for Non-Members; use only official licensed route.", restricted=True)
    tianchi = rights(access="Organizer/Tianchi terms and permission for the exact dataset version; registration route.", restricted=True)
    nd = rights(raw="CC BY-NC-ND 4.0", ann="CC BY-NC-ND 4.0", access="Use official release in unchanged form; no derivatives distributed.")
    results = [
        source("COW-1.1", "Chinese Open WordNet", "LEXICON", "https://bond-lab.github.io/cow/", "1.1", ["zh-Hans"],
               ["synset", "sense", "lexical_entry", "relation"], "LOCAL_EXISTING",
               rights(raw="COW WordNet-style license", ann="COW WordNet-style license",
                      attribution=["Chinese Open WordNet; Shan Wang and Francis Bond", "Open Multilingual Wordnet en:2.0"]),
               "Reuse original record IDs; English dependencies retain separate attribution, release and rights.",
               reported={"synsets": 46189, "senses": 105175, "lexical_entries": 82660}, guidelines="PUBLIC_DATA_FORMAT"),
        source("OMW-EN-2.0", "Open Multilingual Wordnet English 2.0 dependency", "LEXICON", "https://omwn.org/", "2.0", ["en"],
               ["synset", "relation", "definition"], "LOCAL_EXISTING",
               rights(raw="Princeton WordNet License", ann="Princeton WordNet License", attribution=["Open Multilingual Wordnet; Princeton University"]),
               "Qualified en:2.0 lookup already frozen in NLP-Foundation-01. Its own definitions and relations preserve lineage."),
        source("HOWNET-OPEN", "OpenHowNet / HowNet core", "LEXICON", "https://github.com/thunlp/OpenHowNet", "foundation-frozen",
               ["zh-Hans", "en"], ["word_sense", "sememe", "relation"], "LOCAL_EXISTING", rights(code="MIT"),
               "Official data portal timed out; repository MIT API code license does not resolve core data rights. Private frozen reuse only.",
               reported={"senses": 237974, "sememes": 2540}),
        source("CTB9", "Chinese Treebank 9.0", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2016T13", "9.0", ["zh-Mandarin"],
               ["segmentation", "POS", "constituency"], "OFFICIAL_ACCESS", ldc, "Full source requires LDC access. Public catalog and documentation are metadata.",
               "2016-06-15", {"sentences": 132076, "words": 2084387, "files": 3726}, "LDC2016T13", scheme="Penn Chinese Treebank",
               process={"checks": "automatic verification and manual checks per LDC"}),
        source("SPS-V1", "Chinese Sentence Pattern Structure Treebank", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2025T06", "1.0",
               ["zh-Mandarin", "lzh"], ["lexical sense", "structural mode", "clause syntax", "inter-clause relation"], "OFFICIAL_ACCESS", ldc,
               "Full source requires LDC access. Distinct Mandarin and Classical profiles are needed.", reported={"sentences": 5016, "tokens": 119627},
               canonical="LDC2025T06", scheme="Chinese Sentence Pattern Structure", process={"checks": "automatic verification and manual checks per LDC"}),
        source("UD-2.19", "Universal Dependencies official release", "TREEBANK", "https://universaldependencies.org/download.html", "2.19",
               ["multilingual"], ["POS", "features", "dependency"], "OPEN",
               rights(access="Per-treebank license; public release at hdl:11234/1-6316."),
               "Manifest covers five immutable official repository archives at r2.19; aggregate multilingual archive not duplicated locally.",
               UD_RELEASE, {"treebanks": 402, "languages": 226}, "hdl:11234/1-6316", guidelines="PUBLIC_UD"),
        source("CFSP-2024", "Chinese Frame Semantic Parsing Evaluation 2024", "TREEBANK", "https://aclanthology.org/2024.ccl-3.4/", "2024 task",
               ["zh"], ["construction target", "frame", "argument", "role"], "ACCESS_PENDING", tianchi,
               "Official shared task and organizer repository document registration and non-profit use. No corpus or license lineage acquired.",
               reported={"examples_approx": 22000, "frames_approx": 695}, canonical="2024.ccl-3.4"),
        source("CFSP-2025", "Chinese Frame Semantic Parsing nested-role extension", "TREEBANK", "https://aclanthology.org/2025.ccl-2.7/", "2025 task",
               ["zh"], ["frame", "nested argument", "role"], "ACCESS_PENDING", tianchi,
               "Paper describes extension, not dataset terms; no exact-version licensed files available through verified route.",
               reported={"examples_approx": 22000, "frames": 703, "role_types": 101}, canonical="2025.ccl-2.7"),
        source("CPB-3.0", "Chinese Proposition Bank 3.0", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2013T13", "3.0", ["zh"],
               ["predicate", "roleset", "argument"], "OFFICIAL_ACCESS", ldc,
               "CTB 7.0 source dependency, roleset-specific labels. Historical CPB 1.0 frame preview does not supply 3.0 records.",
               reported={"verb_instances": 173206, "noun_instances": 14525, "framesets": 26467}, canonical="LDC2013T13"),
        source("CAMR-2.0", "Chinese Abstract Meaning Representation 2.0", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2021T13", "2.0", ["zh"],
               ["sentence graph", "concept alignment", "relation alignment", "dependency"], "OFFICIAL_ACCESS", ldc,
               "Aligned with CTB 8.0. Public catalog only; corpus requires LDC access.",
               reported={"sentences": 20078}, canonical="LDC2021T13"),
        source("CPG-2024", "Chinese Parataxis Graph Parsing", "TREEBANK", "https://github.com/gertrude95/Chinese-Parataxis-Graph-Parsing",
               "2024 task", ["zh"], ["event/entity graph", "coreference", "modality", "time/space", "discourse"], "ACCESS_PENDING",
               rights(access="Organizer clarification required; no repository data license found."),
               "README split numbers are provisional. No raw data acquired.", reported={"provisional_split_sizes": [2000, 1000, 1000, 1000]}),
        source("FIE-2025", "Chinese Factivity Inference Evaluation", "CORPUS", "https://aclanthology.org/2025.ccl-2.20/", "2025 task", ["zh"],
               ["factivity", "veridicality", "pragmatics"], "ACCESS_PENDING", tianchi,
               "Tianchi hosting verified from overview. Exact dataset use terms pending; constructed and corpus examples must stay distinct.",
               reported={"expert_labeled_approx": 3000, "constructed": 845, "selected_from_corpora": 2143},
               canonical="2025.ccl-2.20", process={"annotation": "expert linguistic labeling reported"}),
        source("CHILDES-ZH", "CHILDES Chinese languages", "CORPUS", "https://talkbank.org/childes/access/Chinese/", "online corpus index",
               ["zh-Hans-child-directed", "yue-Hant-child-directed"], ["dialogue", "developmental speech"], "REGISTRATION_REQUIRED",
               rights(raw="TalkBank FAQ CC BY-NC-SA 4.0; Ground Rules CC BY-NC-SA 3.0; verify corpus-specific precise terms",
                      access="Free account and corpus-specific terms required; additional controls may apply to media.", restricted=True),
               "FAQ and Ground Rules disagree on license version. No raw transcripts/media acquired or sent to teachers."),
        source("NATURALCONV", "NaturalConv", "CORPUS", "https://ailab.tencent.com/ailab/nlp/dialogue/", "Tencent release 2021", ["zh"],
               ["dialogue", "news grounding"], "ACCESS_PENDING",
               rights(raw="Tencent AI Lab NaturalConv Dataset Terms and Conditions", ann="Same dataset terms", restricted=True,
                      access="Limited personal non-commercial use; official Tencent bytes and archive terms required; no dataset/derivative redistribution.",
                      attribution=["Xiaoyang Wang, Chen Li, Jianqiao Zhao and Dong Yu (AAAI-21)"]),
               "Official Tencent terms PDF available. Live project route returned DNS failure or Tencent Yuanbao HTML instead of dataset. Exact archive terms unavailable.",
               reported={"dialogs": 19919, "utterances_approx": 400000, "grounding_documents_approx": 6500}),
        source("KDCONV", "KdConv", "CORPUS", "https://github.com/thu-coai/KdConv", "653db76432de09a004ba708a68f8bbd5500e6bec", ["zh"],
               ["dialogue", "knowledge graph grounding"], "ACCESS_PENDING", rights(code="Apache-2.0"),
               "Public Apache license and data directory listing verified; no separate data/KG terms found in the pinned tree. No conversion.",
               reported={"dialogs_approx": 4500, "utterances_approx": 86000}),
        source("CGED", "Chinese Grammatical Error Diagnosis", "CORPUS", "https://github.com/blcuicall/cged_datasets", "multi-year official index",
               ["zh-Hans-learner", "zh-Hant-learner"], ["error span", "correction"], "NOT_USED", nd,
               "Policy limited to research/evaluation/public-benefit use; annotation conventions differ by year. No files ingested."),
        source("MAGICDATA-RAMC", "MAGICDATA Mandarin Chinese Conversational Speech Corpus", "CORPUS", "https://www.openslr.org/123/", "SLR123",
               ["zh-Mandarin-spoken"], ["speech", "transcript"], "NOT_USED", nd,
               "Speech extension deferred. Source restrictions preclude releasing modified audio or transcript derivatives.",
               reported={"hours": 180, "speakers": 663}, canonical="SLR123"),
        source("CAMRP-2026", "Chinese AMR discourse-level evaluation", "TREEBANK", "https://github.com/GoThereGit/Chinese-AMR", "2026 task",
               ["zh"], ["discourse coreference", "zero anaphora", "discourse relation"], "ACCESS_PENDING", rights(restricted=True),
               "Official repository describes tasks but corpus release and access terms remain TBD. No files acquired."),
        source("CFN-1.0-DOC-SAMPLES", "Chinese Frame Semantics 1.0 documentation example", "ANNOTATION_GUIDELINE", CFN_URL, "1.0", ["zh-Hans"],
               ["token", "frame", "element"], "LOCAL_EXISTING",
               rights(raw="CC BY-NC 4.0 per official project documentation", ann="CC BY-NC 4.0", attribution=["SXUNLP organizers"]),
               "One official published example from NLP-Foundation-01. Original 2023-era example only; not CCFSP 2024/2025 data or blind gold.",
               scheme="CFN-1.0-FE", guidelines="PUBLIC_FIELD_CONTRACT"),
        source("CPB-1.0-PREVIEW", "Chinese Proposition Bank 1.0 preview", "ANNOTATION_GUIDELINE", "https://catalog.ldc.upenn.edu/LDC2005T23",
               "1.0 sample", ["zh"], ["predicate frame", "roleset"], "LOCAL_EXISTING", rights(access="LDC official preview; full corpus restricted."),
               "Historical NLP-IR local XML role-definition preview; separate source from CPB 3.0 and not counted as sentence data."),
        source("CCGBANK-EN", "CCGbank English", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2005T13", "1.1", ["en"],
               ["CCG derivation", "predicate argument structure"], "NOT_USED", ldc,
               "P2 theory comparison. English automatic conversion from Penn Treebank 2, not Chinese evidence.",
               "2005-05-15", {"sentences_approx": 49000}, "LDC2005T13"),
        source("CDTB-0.5", "Chinese Discourse Treebank", "TREEBANK", "https://catalog.ldc.upenn.edu/LDC2014T21", "0.5", ["zh-Mandarin"],
               ["discourse connective", "argument structure"], "OFFICIAL_ACCESS", ldc,
               "P2 newswire discourse extension based on CTB 8.0; not independent of that source.", canonical="LDC2014T21"),
        source("UD-LZH-KYOTO", "UD Classical Chinese Kyoto", "TREEBANK", "https://universaldependencies.org/treebanks/lzh_kyoto/", "UD r2.19 index",
               ["lzh"], ["dependency"], "NOT_USED", rights(access="Exact release and applicable treebank license to be rechecked at acquisition."),
               "P2 Classical Chinese track. Keep lzh separate from modern Mandarin and Classical text in SPS."),
        source("SINICA-UD-CONVERSION", "Sinica Mandarin Treebank to UD", "PAPER", "https://aclanthology.org/2022.law-1.4/", "2022",
               ["zh-Hant-TW"], ["constituency", "POS", "role", "dependency"], "NOT_USED", rights(),
               "P2 Taiwanese Mandarin distinct profile. Official converter paper supplies mapping evidence, not a license for corpus files."),
        source("UD-WUU-SHUD", "UD Shanghainese ShUD", "TREEBANK", "https://universaldependencies.org/treebanks/wuu_shud/", "UD r2.19 index",
               ["wuu"], ["dependency"], "NOT_USED", rights(access="Exact release terms needed before ingestion."),
               "P2 regional-language route. Use a separate profile, never collapse into Mandarin."),
        source("UD-ZH-PATENTCHAR", "UD Chinese PatentChar", "TREEBANK", "https://universaldependencies.org/treebanks/zh_patentchar/", "UD r2.19 index",
               ["zh-Hans-patent"], ["character-level dependency"], "NOT_USED", rights(access="Exact release terms needed before ingestion."),
               "P2 domain-specific route. Character-level annotations and patent register require separate comparisons."),
    ]
    return results + [ud_source(identifier) for identifier in UD] + [ud_source("UD-GSDSIMP", historical=True)]
