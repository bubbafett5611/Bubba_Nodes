from __future__ import annotations

import json
from pathlib import Path

from ..compat.paths import get_user_directory


def store_path(filename: str) -> Path:
    return get_user_directory() / "bubba_nodes" / filename


def read_store(filename: str) -> dict[str, dict]:
    path = store_path(filename)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def write_store(filename: str, presets: dict[str, dict]) -> None:
    path = store_path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(presets, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def store_stamp(filename: str) -> int:
    path = store_path(filename)
    return path.stat().st_mtime_ns if path.exists() else 0
