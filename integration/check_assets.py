"""Verify core indexes finalized Bubba bytes, with an isolated in-memory catalog."""

import asyncio
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [os.environ.get("COMFY_ROOT", str(ROOT.parents[1])), str(ROOT)]
sys.argv = [sys.argv[0], "--cpu"]

import torch
import folder_paths
from comfy.cli_args import args
from app.database import db
from app.assets import mode
from app.assets.manager import AssetsEnabled, NoAssets
from app.assets.database.models import AssetContent
from server import PromptServer
from src.bubba_nodes.nodes.save_image import BubbaSaveImage
from src.bubba_nodes.models import BubbaMetadata

work = ROOT / ".test_tmp" / "assets_check"
work.mkdir(parents=True, exist_ok=True)
(work / "user").mkdir(exist_ok=True)
folder_paths.set_output_directory(str(work))
folder_paths.set_user_directory(str(work / "user"))
args.database_url = "sqlite:///:memory:"
args.disable_assets = False
args.enable_asset_hashing = True
db.init_db()
mode.init(args)
manager = AssetsEnabled(args)
loop = asyncio.new_event_loop()
PromptServer(loop, manager)
image = torch.full((1, 16, 16, 3), 0.5)
for a1111 in (False, True):
    output = BubbaSaveImage.execute(
        image=image, metadata=BubbaMetadata(seed=42, positive_prompt="test"), save_prefix="indexed", save_a1111_metadata=a1111
    )
    path = Path(output.result[2])
    digest = hashlib.sha256(path.read_bytes()).digest()
    asset = manager.register_executed_output(str(path), None)
    assert asset is not None
    with db.create_session() as session:
        content = session.get(AssetContent, asset.content_id)
        assert content.size_bytes == path.stat().st_size
        assert content.mtime_ns == path.stat().st_mtime_ns
        assert Path(content.path) == path
    assert hashlib.sha256(path.read_bytes()).digest() == digest
    assert NoAssets(args).register_executed_output(str(path), None) is None
    print(f"PASS asset final-byte indexing and disabled-assets behavior; A1111={a1111}")
loop.close()
