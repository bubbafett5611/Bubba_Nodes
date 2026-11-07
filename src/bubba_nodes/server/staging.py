"""On-disk capture staging shared by the Discord and Immich send nodes."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

# Execution IDs: a node ID, or a subgraph path such as "12:5".
_STAGING_ID_RE = re.compile(r"^(?=.{1,128}$)[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)*$")


def staging_name(staging_id: Any, error: str) -> str:
    """Validate an execution ID and map it to a Windows-safe directory name."""
    value = str(staging_id or "").strip()
    if not _STAGING_ID_RE.fullmatch(value):
        raise ValueError(error)
    # ":" is forbidden in Windows file names; "." never appears in a valid ID.
    return value.replace(":", ".")


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=path.parent, suffix=".tmp") as handle:
            temp_path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def publish_directory(source: Path, target: Path) -> None:
    """Replace target with a fully written source directory."""
    if target.exists():
        shutil.rmtree(target)
    for attempt in range(5):
        try:
            source.rename(target)
            return
        except PermissionError:
            # Windows can briefly hold handles on a just-deleted directory.
            if attempt == 4:
                raise
            time.sleep(0.02 * (attempt + 1))
