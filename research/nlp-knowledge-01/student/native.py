"""Load the frozen EM01 dependency and invocation engine. Codex, 2026-12-01."""

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys

LOCK = Path(__file__).with_name("native_lock.json")


def text_hash(path):
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def load_native(native_root):
    """Verify all importable native files before loading an isolated package."""
    folder = Path(native_root).resolve()
    spec_data = json.loads(LOCK.read_bytes())
    required = spec_data["files"]
    for name, expected in required.items():
        if text_hash(folder / name) != expected:
            raise ValueError(f"EM01 source drift: {name}")
    package_name = "_nlpk_frozen_em01_" + hashlib.sha256(str(folder).encode()).hexdigest()[:16]
    if package_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            package_name, folder / "__init__.py", submodule_search_locations=[str(folder)]
        )
        package = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = package
        spec.loader.exec_module(package)
    memory = importlib.import_module(package_name + ".memory")
    store = importlib.import_module(package_name + ".store")
    return memory, store, spec_data
