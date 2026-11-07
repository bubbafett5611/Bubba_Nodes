"""Run in a fresh process, outside tests/conftest.py's runtime mocks."""

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path.insert(0, str(ROOT))
sys.argv = [sys.argv[0], "--cpu"]

from src.bubba_nodes.nodes import V3_NODE_CLASSES, _NODE_SPECS, comfy_entrypoint


async def main():
    extension = await comfy_entrypoint()
    classes = await extension.get_node_list()
    assert classes == V3_NODE_CLASSES
    assert {(c.__module__.split(".")[-1], c.__name__) for c in classes} == {(s.module_name, s.class_name) for s in _NODE_SPECS}
    ids = []
    for cls in classes:
        schema = cls.GET_SCHEMA()
        schema.validate()
        ids.append(schema.node_id)
    assert len(ids) == len(set(ids)), "Duplicate node IDs"
    print(f"Validated {len(ids)} native node schemas against real ComfyUI")


if __name__ == "__main__":
    asyncio.run(main())
