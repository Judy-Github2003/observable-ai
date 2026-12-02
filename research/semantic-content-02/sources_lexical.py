"""源语义知识提取器。Codex，2026-12-02。

构建期读取 SR02 已锁定的本机文件。不得将此模块返回的原始词义发布到 Git。
"""
from csv import DictReader, QUOTE_NONE
from functools import lru_cache
from hashlib import file_digest, sha256
import json
from pathlib import Path
import unicodedata


HOWNET = "HOWNET-OPEN"
MICLS = "MICLS"
HOWNET_NORMALIZED = "build/nlp-foundation-01/normalized/HOWNET-OPEN.jsonl"
SR02 = "build/semantic-resource-02"
ZH = "zh-Hans-Mandarin-Modern"


def _digest(*parts):
    return sha256("\0".join(map(str, parts)).encode("utf-8")).hexdigest()


def _form(value):
    return unicodedata.normalize("NFC", value.strip()) if isinstance(value, str) else ""


def _file_sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


@lru_cache(maxsize=4)
def _audit(root):
    return json.loads((root / SR02 / "private/LOCAL_FILE_HASHES.json").read_bytes())


@lru_cache(maxsize=4)
def _receipt_files(root):
    lock = root / SR02 / "worktree/research/semantic-resource-02/DOWNLOAD_MANIFEST.json"
    docs = json.loads(lock.read_bytes())
    return {f["path"]: f for r in docs["receipts"] for f in r["files"]}


def _known_file(root, path):
    """复用上一轮固定路径并重新核验其文件本身，而非只相信清单。"""
    rel = path.relative_to(root).as_posix()
    lock = _receipt_files(root)[rel]
    if path.stat().st_size != lock["bytes"] or _file_sha(path) != lock["sha256"]:
        raise ValueError(f"SR02 locked input drift: {rel}")
    return lock["sha256"]


def _nko_membership(root, source):
    path = root / "build/nlp-knowledge-01/private/membership.json"
    rows = json.loads(path.read_bytes())["record_membership"]
    return [item for item in rows if item["source_id"] == source]


def _local_nko_prior(root, source):
    """历史试验中已用过或封存评测用的原生项保守排除，避免重复计数。"""
    return {item["native_record_id"] for item in _nko_membership(root, source)}


def _normalized(root, source, relative_path):
    record = _audit(root)["foundation_normalized"][source]
    p = root / relative_path
    if p.stat().st_size != record["bytes"] or _file_sha(p) != record["sha256"]:
        raise ValueError(f"normalized source bytes or SHA-256 differ: {source}")
    with p.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            native = row["provenance"]["source_records"][0]
            if native["source_id"] != source or native["version"] != record["version"]:
                raise ValueError(f"inconsistent normalized provenance: {source}")
            yield row["record_kind"], row["knowledge"], native


def _is_chinese(word):
    # 包含扩展区汉字；带字母的混合词形仍保留原始拼写。
    return any(unicodedata.name(char, "").startswith("CJK UNIFIED IDEOGRAPH") for char in word)


def _tree_valid(tree):
    return (isinstance(tree, list) and bool(tree) and
            all(isinstance(branch, list) and branch and
                all(isinstance(node, dict) and node.get("name") for node in branch) for branch in tree))


def _hownet_assertion(data):
    word = _form(data.get("forms", {}).get("zh"))
    pos = _form(data.get("pos", {}).get("zh"))
    definition = data.get("definition")
    tree = data.get("definition_tree")
    if not (_is_chinese(word) and pos and isinstance(definition, str) and definition.strip() and _tree_valid(tree)):
        return None
    semantic = json.dumps([word, pos, tree], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return word, pos, definition, tree, _digest(semantic)


def _historical_hownet_assertions(root, members):
    """历史义项以正规化文件的原始偏移和逐行 pin 精确重放。"""
    seen = {}
    with (root / HOWNET_NORMALIZED).open("rb") as source:
        for item in members:
            if item["kind"] != "sememe_sense":
                continue
            source.seek(item["offset"])
            data = source.readline()
            if sha256(data).hexdigest() != item["normalized_line_sha256"]:
                raise ValueError("NKO historical HowNet source line changed")
            row = json.loads(data)
            native = row["provenance"]["source_records"][0]
            if row["record_kind"] != item["kind"] or native["record_id"] != item["native_record_id"]:
                raise ValueError("NKO historical HowNet native identity changed")
            candidate = _hownet_assertion(row["knowledge"])
            if candidate is not None:
                seen.setdefault(candidate[-1], item["native_record_id"])
    return seen


def hownet_senses(root, on_alias=None):
    """输出有效、不同的源义项断言，可选择记录原生 ID 仅表达同一 KDML 断言的证据。"""
    root = Path(root)
    members = _nko_membership(root, HOWNET)
    already = {item["native_record_id"] for item in members}
    seen = _historical_hownet_assertions(root, members)
    for kind, data, native in _normalized(root, HOWNET, HOWNET_NORMALIZED):
        if kind != "sememe_sense":
            continue
        sid = str(data["sense_id"])
        assertion = _hownet_assertion(data)
        if sid != native["record_id"] or sid in already or assertion is None:
            continue
        word, pos, definition, tree, signature = assertion
        canonical = seen.setdefault(signature, sid)
        if canonical != sid:
            if on_alias is not None:
                on_alias(sid, canonical, signature, canonical in already)
            continue
        yield {
            "kind": "LEXICAL_SENSE_CLASS", "key": sid, "source": HOWNET,
            "version": native["version"], "file_sha": native["source_file_sha256"], "language": ZH,
            "payload": {"native_sense_id": sid, "form": word, "pos": pos,
                        "definition": definition, "definition_tree": tree, "definition_scheme": "HowNet KDML",
                        "assertion_sha256": signature, "semantic_namespace": HOWNET,
                        "runtime_lookup": "contextual-sense-candidates"},
            "query": word, "origin": "SOURCE_NORMALIZED", "split": None, "group": None, "span": None,
            "rights": "LOCAL_ONLY", "semantic_key": "HOWNET-OPEN:sense-assertion:" + signature, "dependencies": [],
        }


def _context_fold(value):
    return "".join(char for char in value
                   if not char.isspace() and not unicodedata.category(char).startswith("P"))


def micls_contexts(root, splits=("train", "val", "test"), *, exclude_splits=()):
    """同一目标和语境保留成组选项；无金标的 OOV 一律不计入知识。"""
    root = Path(root)
    directory = root / SR02 / "private/downloads/MICLS"
    versions = json.loads((root / SR02 / "worktree/research/semantic-resource-02/metadata/records-lexical.json").read_bytes())
    version = next(row["version"] for row in versions if row["resource_id"] == MICLS)
    if set(splits) & set(exclude_splits):
        raise ValueError("selected MiCLS splits cannot also be excluded")
    heldout = set()
    for split in exclude_splits:
        path = directory / (split + ".tsv")
        _known_file(root, path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE):
                folded = _context_fold(_form(row.get("context")))
                if folded:
                    heldout.add(folded)
    contexts = {}
    source_shas = {}
    for split in splits:
        path = directory / (split + ".tsv")
        source_shas[split] = _known_file(root, path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE):
                form, context = _form(row.get("word")), _form(row.get("context"))
                definition = _form(row.get("definition"))
                label = row.get("label")
                if not (form and context and definition and label in ("0", "1") and form in context):
                    continue
                if heldout and _context_fold(context) in heldout:
                    continue
                record = contexts.setdefault((form, context), {})
                record.setdefault(split, {}).setdefault(definition, set()).add(int(label))
    for (form, context), by_split in contexts.items():
        labels = {}
        for definitions in by_split.values():
            for definition, values in definitions.items():
                labels.setdefault(definition, set()).update(values)
        # 跨分片同一候选标签矛盾的证据需先隔离；正义缺失不能作消歧断言。
        if any(len(v) != 1 for v in labels.values()) or not any(v == {1} for v in labels.values()):
            continue
        first = next(iter(by_split))
        context_id = _digest(form, context)
        starts = [i for i in range(len(context)) if context.startswith(form, i)]
        senses = [{"definition": d, "licensed_match": values == {1}}
                  for d, values in sorted(labels.items())]
        yield {
            "kind": "WSD_CONTEXT_OBSERVATION", "key": context_id, "source": MICLS,
            "version": version, "file_sha": source_shas[first], "language": ZH,
            "payload": {"form": form, "context": context, "context_sha256": _digest(context),
                        "candidate_definitions": senses, "source_splits": list(by_split),
                        "source_files": {split: source_shas[split] for split in by_split},
                        "target_spans": [[i, i + len(form)] for i in starts],
                        "analysis_status": "MULTIPLE_MATCHES" if sum(s["licensed_match"] for s in senses) > 1 else "RESOLVED",
                        "sense_scheme": MICLS + ":candidate-definition"},
            "query": form, "origin": "SOURCE_NORMALIZED", "split": first, "group": context_id,
            "span": {"start": starts[0], "end": starts[0] + len(form)} if len(starts) == 1 else None,
            "rights": "LOCAL_ONLY", "semantic_key": "MICLS:target-context:" + context_id, "dependencies": [],
        }



def _source_version(root, source):
    catalog = root / SR02 / "worktree/research/semantic-resource-02/metadata/resource_records.json"
    sources = json.loads(catalog.read_bytes())
    version = next(row["version"] for row in sources if row["resource_id"] == source)
    if not version:
        raise ValueError(f"missing SR02 version for {source}")
    return version


def _relation(source, version, file_sha, language, rel, left, right, query,
              endpoints, *, locator=None, scope=None, kind="DIRECTED_LEXICAL_RELATION", dependencies=()):
    key = _digest(source, rel, left, right)
    return {
        "kind": kind, "key": key, "source": source, "version": version,
        "file_sha": file_sha, "language": language,
        "payload": {"from_id": left, "to_id": right, "relation": rel, "namespace": source,
                    "direction": "from_to", "endpoint_evidence": endpoints,
                    "scope": scope, "source_locator": locator},
        "query": query, "origin": "SOURCE_NORMALIZED", "split": None, "group": None, "span": None,
        "rights": "LOCAL_ONLY", "semantic_key": "relation:" + key, "dependencies": list(dependencies),
    }


def thuocl_memberships(root):
    """官方领域收录是一条词形到原生领域的有向关系，保留上游专名字段边界。"""
    from io import TextIOWrapper
    from pathlib import PurePosixPath
    from zipfile import ZipFile

    root = Path(root)
    source = "THUOCL"
    version = _source_version(root, source)
    archive_path = root / SR02 / "private/downloads/THUOCL/THUOCL.zip"
    file_sha = _known_file(root, archive_path)
    seen = set()
    with ZipFile(archive_path) as archive:
        for name in sorted(archive.namelist()):
            member = PurePosixPath(name)
            if member.suffix != ".txt" or member.parent.name != "data":
                continue
            domain = member.stem.removeprefix("THUOCL_")
            if not domain or len(domain) > 32:
                continue
            domain_id = f"{source}:domain:{domain}"
            with archive.open(name) as file, TextIOWrapper(file, encoding="utf-8-sig") as data:
                for number, row in enumerate(data, 1):
                    columns = row.rstrip("\r\n").split("\t")
                    if len(columns) != 2:
                        continue
                    form = _form(columns[0])
                    key = (domain, form)
                    if not _is_chinese(form) or key in seen:
                        continue
                    seen.add(key)
                    form_id = f"{source}:term:{_digest(form)}"
                    yield _relation(source, version, file_sha, ZH, "listed_in_domain",
                                    form_id, domain_id, form,
                                    {"from": {"native_type": "lexical_form", "form": form},
                                     "to": {"native_type": "list_domain", "domain": domain}},
                                    locator={"member": name, "line": number},
                                    scope="observed vocabulary membership in the original term list",
                                    kind="DOMAIN_MEMBERSHIP")


def hownet_taxonomy(root):
    """仅接受源提供的方向、关系与真实义原端点。已封存旧试验条目排除。"""
    root = Path(root)
    catalogue = {}
    prior = _local_nko_prior(root, HOWNET)
    seen = set()
    for kind, data, native in _normalized(root, HOWNET, HOWNET_NORMALIZED):
        if kind == "sememe":
            catalogue[data["sememe_id"]] = data
        elif kind == "sememe_relation":
            left, right, relation = data["source"], data["target"], data["source_relation"]
            key = (left, relation, right)
            if native["record_id"] in prior or left not in catalogue or right not in catalogue or key in seen:
                continue
            seen.add(key)
            yield _relation(HOWNET, native["version"], native["source_file_sha256"],
                            "zh-en-bilingual-metalanguage", relation, left, right,
                            _form(catalogue[left]["forms"]["zh"]),
                            {"from": {"kind": "HowNet sememe", "id": left},
                             "to": {"kind": "HowNet sememe", "id": right}},
                            locator=native["locator"], scope="native sememe taxonomy", kind="SEMEME_RELATION")


def cc_cedict_variants(root):
    """传统到简体是词形层的来源断言。多义或同音不自动推导新的边。"""
    import gzip
    import re

    root = Path(root)
    lock = _audit(root)["existing_sqlite_indexes"]["cedict-current"]["declared_upstream_input"]
    archive = root / lock["path"]
    if archive.stat().st_size != lock["bytes"] or _file_sha(archive) != lock["sha256"]:
        raise ValueError("CC-CEDICT source archive drift")
    source = "CC-CEDICT"
    version = "snapshot-sha256:" + lock["sha256"][:12]
    pattern = re.compile(r"^([^ ]+) ([^ ]+) \[([^\]]+)\] /")
    seen = set()
    with gzip.open(archive, mode="rt", encoding="utf-8-sig") as rows:
        for number, line in enumerate(rows, 1):
            entry = pattern.match(line)
            if entry is None:
                continue
            traditional, simplified, pinyin = map(_form, entry.groups())
            marks = (traditional, simplified, pinyin)
            if (traditional == simplified or marks in seen or
                    not (_is_chinese(traditional) and _is_chinese(simplified))):
                continue
            seen.add(marks)
            left = source + ":traditional:" + _digest(traditional, pinyin)
            right = source + ":simplified:" + _digest(simplified, pinyin)
            yield _relation(source, version, lock["sha256"], "zh-Hant/zh-Hans-Mandarin",
                            "listed_simplification", left, right, traditional,
                            {"from": {"kind": "traditional_form", "form": traditional, "pinyin": pinyin},
                             "to": {"kind": "simplified_form", "form": simplified, "pinyin": pinyin}},
                            locator={"line": number},
                            scope="original paired spellings with shared recorded pronunciation; no sense identity")



def _source_shards(root, exposure):
    """固定旧版本别名，以只读 AST 读取，避免加载半百万 Class。"""
    import ast

    pack = root / "build/executable-semantic-05r2/generated-pack"
    manifest = json.loads((pack / "CLASS_PACK_MANIFEST.json").read_bytes())["files"]
    for path in sorted((pack / "generated_classes_r1").glob(exposure)):
        source = path.read_bytes()
        pin = manifest[path.name]
        if isinstance(pin, dict):
            pin = pin["sha256"]
        if sha256(source).hexdigest() != pin:
            raise ValueError(f"historical generated alias manifest mismatch: {path.name}")
        tree = ast.parse(source)
        index_only = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "_INDEX" for target in node.targets))
        yield ast.literal_eval(index_only)


def exclude_historical_variant_rows(root, candidates):
    """仅保留两个方向上都没有已发布 E05R2 旧别名关系的候选边。"""
    root = Path(root)
    old = set()
    for index in _source_shards(root, "alias_*.py"):
        old.update((_form(form), _form(target)) for form, links in index.items() for _, target, _, _ in links)
    if not old:
        raise ValueError("could not establish historical alias baseline")
    for source in candidates:
        endpoints = source["payload"]["endpoint_evidence"]
        left, right = (endpoints[end]["form"] for end in ("from", "to"))
        if (left, right) not in old and (right, left) not in old:
            yield source


def _json_lines(path):
    with path.open(encoding="utf-8") as source:
        for line in source:
            yield json.loads(line)


def tongjiazi_relations(root):
    """历史通假和形声关系分别保留，不作为通用现代中文字形等价。"""
    root = Path(root)
    source = "TONGJIAZI-CCL2023"
    version = _source_version(root, source)
    download = root / SR02 / "private/downloads" / source
    path = next(download.rglob("nodes.jsonl"))
    _known_file(root, path)
    nodes = {}
    for row in _json_lines(path):
        if row["字"] in nodes:
            raise ValueError("non-unique native Tongjiazi node spelling")
        nodes[row["字"]] = str(row["节点ID"])
    for filename, label, identity, from_column, to_column in [
        ("tongjia_links.jsonl", "attested_borrowing_to_standard_character",
         "通假字关系ID", "通假字", "正字"),
        ("xingsheng_links.jsonl", "attested_phonetic_component",
         "形声关系ID", "形声字", "声旁"),
    ]:
        path = next(download.rglob(filename))
        file_sha = _known_file(root, path)
        links = {}
        for relation in _json_lines(path):
            left, right = relation[from_column], relation[to_column]
            if left not in nodes or right not in nodes or left == right:
                continue
            witnesses = links.setdefault((left, right), [])
            witnesses.append({"native_relation_id": relation[identity],
                              "evidence_corpus_ids": relation.get("关联语料ID集合", [])})
        for (left, right), witnesses in links.items():
            yield _relation(source, version, file_sha, "lzh-Classical-Chinese", label,
                            source + ":node:" + nodes[left], source + ":node:" + nodes[right], left,
                            {"from": {"form": left, "native_node_id": nodes[left]},
                             "to": {"form": right, "native_node_id": nodes[right]}},
                            locator={"member": filename, "witnesses": witnesses},
                            scope="native ancient written-resource relation; language and direction restricted")


def _definition_roles(branch, location, catalogue, head=None):
    """按源定义位置提取语义角色弧，左端为局部定义节点，右端为义原填充项。"""
    if not isinstance(branch, (list, tuple)):
        return
    for index, item in enumerate(branch):
        if not isinstance(item, dict):
            continue
        path = (*location, index)
        atom, role = item.get("name"), item.get("role")
        if head is not None and atom in catalogue and isinstance(role, str) and role.strip():
            yield head, role, atom, path
        next_head = (atom, path) if atom in catalogue else None
        yield from _definition_roles(item.get("children"), path, catalogue, next_head)


def hownet_frame_relations(root, active_sense_ids):
    """实际 KDML 已标记关系，只依赖同 Release 的激活义项。"""
    root = Path(root)
    catalogue = set()
    for kind, data, _ in _normalized(root, HOWNET, HOWNET_NORMALIZED):
        if kind != "sememe":
            break
        catalogue.add(data["sememe_id"])
    if not catalogue:
        raise ValueError("the native HowNet sememe catalogue is absent")
    for row in hownet_senses(root):
        sid = row["key"]
        if sid not in active_sense_ids:
            continue
        seen = set()
        for branch_no, branch in enumerate(row["payload"]["definition_tree"]):
            for (head, parent_path), role, atom, child_path in _definition_roles(branch, (branch_no,), catalogue):
                left = HOWNET + ":sense:" + sid + ":node:" + "/".join(map(str, parent_path))
                label = "KDML:" + role
                assertion = (left, label, atom)
                if assertion in seen:
                    continue
                seen.add(assertion)
                yield _relation(HOWNET, row["version"], row["file_sha"], ZH, label,
                                left, atom, row["query"],
                                {"from": {"native_sense_id": sid, "head_sememe": head, "path": parent_path},
                                 "to": {"native_sememe_id": atom, "path": child_path}},
                                locator={"member_key": sid},
                                scope="typed local link asserted in the original KDML structure, not a world fact",
                                kind="SEMEME_RELATION",
                                dependencies=[["LEXICAL_SENSE_CLASS", HOWNET, sid]])



def micls_training_contexts(root):
    return micls_contexts(root, ("train",), exclude_splits=("val", "test"))


def active_hownet_frame_relations(root):
    """使用通过验收的首批义项作为依据，避免读取正在写入的活动库。"""
    import sqlite3
    from contextlib import closing

    root = Path(root)
    build = root / "build/semantic-content-02"
    previous = build / "private/first-verified.sqlite"
    receipt = Path(__file__).with_name("evidence") / "FIRST_BATCH.json"
    pin = json.loads(receipt.read_bytes())["active"]["data_and_code_sha256"]["activation_db"]
    if _file_sha(previous) != pin:
        raise ValueError("verified first lexical checkpoint drifted")
    with closing(sqlite3.connect(previous.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        active = {key for (key,) in db.execute("""
            SELECT json_extract(knowledge.body, '$.source_lineage[0].native_record_id')
            FROM knowledge JOIN batch ON batch.id = knowledge.batch_id
            WHERE knowledge.kind='LEXICAL_SENSE_CLASS' AND knowledge.source=? AND batch.total>0
            """, (HOWNET,))}
    if not active:
        raise ValueError("there are no published HowNet senses owning the relationship candidates")
    yield from hownet_frame_relations(root, active)
