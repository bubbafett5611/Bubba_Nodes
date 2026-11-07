"""Opt-in full floating checkpoint merge/save/reload; all output stays in .test_tmp."""

import argparse
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--checkpoint", required=True)
options = parser.parse_args()
ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path[:0] = [str(CORE), str(ROOT)]
sys.argv = [sys.argv[0], "--cpu"]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
import folder_paths
from utils.extra_config import load_extra_path_config
from src.bubba_nodes.compat.checkpoint_io import load_torch_file
from src.bubba_nodes.compat.core_nodes import load_checkpoint
from src.bubba_nodes.utils.checkpoint_merge import (
    load_checkpoint_state_dict,
    binary_merge_state_dict,
    save_checkpoint_merge,
)

if (CORE / "extra_model_paths.yaml").exists():
    load_extra_path_config(str(CORE / "extra_model_paths.yaml"))
state, metadata = load_checkpoint_state_dict(options.checkpoint)
merged, _ = binary_merge_state_dict(state, state, 0.5)
work = ROOT / ".test_tmp" / "checkpoint_roundtrip"
work.mkdir(parents=True, exist_ok=True)
folder_paths.folder_names_and_paths["checkpoints"] = ([str(work)], {".safetensors"})
path, name = save_checkpoint_merge(merged, "float_smoke", metadata, overwrite=True)
reloaded, reloaded_metadata = load_torch_file(str(path))
assert reloaded.keys() == merged.keys()
assert all(
    value.dtype == reloaded[key].dtype and torch.equal(value.reshape(-1).view(torch.uint8), reloaded[key].reshape(-1).view(torch.uint8))
    for key, value in merged.items()
)
assert reloaded_metadata == metadata
del state, merged, reloaded
model, clip, vae = load_checkpoint(name)
assert model is not None and clip is not None and vae is not None
print(f"PASS floating checkpoint merge/save/reload: tensor and metadata fidelity, core MODEL/CLIP/VAE reconstruction; {path}")
