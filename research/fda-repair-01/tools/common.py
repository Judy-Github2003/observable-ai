"""Codex, 2026-12-02. FDA-REPAIR-01 frozen assets and separate scoring/prediction I/O."""
from gzip import open as compressed
from hashlib import file_digest
from pathlib import Path
import json


E3 = "3bca1fd4369d5fe778ba4e9c1b3b785b57b49001"
FDA03 = "28ee12919a0ae939d414ebbc258871302eb8a8b2"
E3_WEIGHTS = "cab5165ac936b441d2480ab2a1e4d6fc0eb2fd8b625381f7f59003e981569f5d"
TASK = Path(__file__).resolve().parents[1]


def checksum(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8"))


def rows(path):
    opener = compressed if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def write_line(stream, record):
    stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def assets(build):
    sl = build / "semantic-learning-02"
    release = sl / "private/release-E3"
    return release, {
        "fda": sl / "ref-fda",
        "source": build / "semantic-content-02/private/release.sqlite",
        "overlay": build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": build / "semantic-conversion-02/private/micls-context-r02.json",
        "source_overlay": release / "data/source_overlay.json",
        "weights": release / "data/release_weights.json",
    }


def verify(build):
    release, loc = assets(build)
    manifest = read(release / "RELEASE_MANIFEST.json")
    if manifest["candidate_commit"] != E3 or manifest["weights_sha256"] != E3_WEIGHTS:
        raise ValueError("Unexpected E3 release identity")
    runtime = {key: checksum(release / "app" / key) for key in manifest["runtime_and_replay_tools_sha256"]}
    if runtime != manifest["runtime_and_replay_tools_sha256"]:
        raise ValueError("Frozen E3 app bytes differ")
    checked = {}
    pins = manifest["assets_sha256"] | {"weights": E3_WEIGHTS, "source_overlay": manifest["private_source_overlay_sha256"]}
    named = loc | {"w1": loc["fda"] / "frozen/checkpoint.json"}
    for key, expected in pins.items():
        checked[key] = checksum(named[key])
        if checked[key] != expected:
            raise ValueError("Frozen release asset differs: " + key)
    for key in ("inputs", "references"):
        folder = "predict-only" if key == "inputs" else "grading-only"
        checked["history_" + key] = checksum(release / folder / (key + ".jsonl"))
        if checked["history_" + key] != manifest["blind"][key + "_sha256"]:
            raise ValueError("Frozen exam asset differs: " + key)
    return {"runtime": E3, "runtime_files": len(runtime), "assets": checked,
            "manifest_sha256": checksum(release / "RELEASE_MANIFEST.json"),
            "formal_entry_sha256": checksum(build.parent / "src/main/kotlin/logic/Main.kt"),
            "formal_build_sha256": checksum(build.parent / "build.gradle.kts")}
