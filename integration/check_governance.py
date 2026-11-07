"""Exercise installed core policy checks on an isolated source-only pack copy."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path[:0] = [str(CORE), str(ROOT)]
sys.argv = [sys.argv[0], "--cpu"]

from app import governance

# Never initialize, replace or weaken the running server's host policy.
# This process checks the core gate on a disposable clean packaging fixture.
work = ROOT / ".test_tmp"
work.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=work, prefix="governance_") as temporary:
    pack = Path(temporary) / "bubba_nodes"
    pack.mkdir()
    shutil.copy2(ROOT / "__init__.py", pack / "__init__.py")
    for directory in ("src", "web"):
        shutil.copytree(ROOT / directory, pack / directory, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
    assert governance.pack_refusal(str(pack)) is None
    digest = governance.pack_digest(str(pack))
    governance.set_custom_node_policy("allowlist", frozenset(), {})
    assert governance.pack_refusal(str(pack)) is not None
    governance.set_custom_node_policy("allowlist", frozenset(), {pack.name: digest})
    assert governance.pack_refusal(str(pack)) is None
    governance.set_custom_node_policy("blocklist", frozenset({pack.name}), {})
    assert governance.pack_refusal(str(pack)) is not None
    print("PASS source-only pack: normal, denied allowlist, matching digest and explicit blocklist")
