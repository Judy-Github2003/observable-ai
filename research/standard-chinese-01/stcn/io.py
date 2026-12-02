"""Codex, 2026-12-03. Portable frozen inputs, evidence fingerprints and separate I/O."""
from dataclasses import asdict, is_dataclass
from gzip import open as gzip_open
from hashlib import file_digest, sha256
from math import isfinite
from pathlib import Path
import json

TASK = Path(__file__).resolve().parents[1]
E3 = "3bca1fd4369d5fe778ba4e9c1b3b785b57b49001"
FR01 = "5d49aa95e7ce90f5b2ccda0040958559d12998df"
E3_WEIGHTS = "cab5165ac936b441d2480ab2a1e4d6fc0eb2fd8b625381f7f59003e981569f5d"


def sha(path):
    with Path(path).open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def plain(item):
    if is_dataclass(item):
        return plain(asdict(item))
    if isinstance(item, dict):
        return {str(k): plain(v) for k,v in item.items()}
    if isinstance(item, (tuple,list)):
        return [plain(x) for x in item]
    if isinstance(item, float) and not isfinite(item):
        return str(item)
    return item


def digest(data):
    return sha256(json.dumps(plain(data), ensure_ascii=False, sort_keys=True, separators=(",",":")).encode()).hexdigest()


def rows(path):
    opener = gzip_open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig") as source:
        for line in source:
            if line.strip():
                yield json.loads(line)


def line(stream, record):
    stream.write(json.dumps(plain(record), ensure_ascii=False, separators=(",",":"), allow_nan=False) + "\n")


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, data):
    Path(path).write_bytes((json.dumps(plain(data), ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())


def local_assets(build):
    sl = build / "semantic-learning-02"
    release = sl / "private/release-E3"
    return {
        "app":release/"app", "fda":sl/"ref-fda", "manifest":release/"RELEASE_MANIFEST.json",
        "weights":release/"data/release_weights.json",
        "source":build/"semantic-content-02/private/release.sqlite",
        "overlay":build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay":build/"semantic-conversion-02/private/micls-context-r02.json",
        "source_overlay":release/"data/source_overlay.json",
        "fda3":build/"failure-diagnosis-03/worktree/research/failure-diagnosis-03",
        "computation":build/"executable-semantic-05r2/worktree/experiments/executable-semantic-05r2/student",
    }
