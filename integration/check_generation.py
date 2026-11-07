"""Opt-in real GPU smoke test using explicitly named installed models; never downloads."""

import argparse
import gc
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--checkpoint", action="append", default=[])
parser.add_argument("--diffusion")
parser.add_argument("--clip")
parser.add_argument("--vae")
parser.add_argument("--clip-type", default="stable_diffusion")
parser.add_argument("--compare", action="store_true", help="Exercise 1-4 comparison slots with None gaps")
options = parser.parse_args()
ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path[:0] = [str(CORE), str(ROOT)]
sys.argv = [sys.argv[0], "--lowvram", "--preview-method", "none"]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
from comfy import model_management
from utils.extra_config import load_extra_path_config
from src.bubba_nodes.compat.core_nodes import empty_image_latent
from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.checkpoint_loader import BubbaCheckpointLoader
from src.bubba_nodes.nodes.diffusion_model_loader import BubbaDiffusionModelLoader
from src.bubba_nodes.nodes.model_components_override import BubbaModelComponentsOverride
from src.bubba_nodes.nodes.simple_prompt_builder import BubbaSimplePromptBuilder
from src.bubba_nodes.nodes.k_sampler import BubbaKSampler
from src.bubba_nodes.nodes.model_compare_loader import BubbaModelCompareLoader

if (CORE / "extra_model_paths.yaml").exists():
    load_extra_path_config(str(CORE / "extra_model_paths.yaml"))


def generate(pipe, label):
    pipe = BubbaSimplePromptBuilder.execute("a red ceramic teapot on a table", "", cleanup=True, dedupe=True, pipe=pipe).result[0]
    pipe = pipe.updated(latent=empty_image_latent(pipe.model, 256, 256, 1))
    result = BubbaKSampler.execute(seed=42, steps=2, cfg=4, sampler_name="euler", scheduler="simple", pipe=pipe)
    image = result.result[1]
    assert image.ndim == 4 and image.shape[-1] == 3 and torch.isfinite(image).all()
    assert result.result[0].metadata.seed == 42
    print(f"PASS {label}: load / encode / architecture-aware latent / sample / decode {tuple(image.shape)}", flush=True)


with torch.inference_mode():
    if options.compare:
        if not options.checkpoint:
            raise ValueError("Comparison testing requires --checkpoint fixtures")
        for selected in ((0,), (0, 2), (0, 2, 3), (0, 1, 2, 3)):
            names = [options.checkpoint[i % len(options.checkpoint)] if i in selected else "None" for i in range(4)]
            latent = {"samples": torch.zeros(1, 4, 32, 32)}
            branches = BubbaModelCompareLoader.execute(*names, pipe=BubbaPipe(latent=latent)).result[:4]
            for i, branch in enumerate(branches):
                assert branch.latent["samples"].data_ptr() != latent["samples"].data_ptr()
                if i not in selected:
                    assert branch.model is None and not branch.metadata.model_name
                    continue
                assert branch.clip is not None and branch.vae is not None
                generate(branch, f"compare {len(selected)} models / slot {i + 1}")
            assert len({b.latent["samples"].data_ptr() for b in branches}) == 4
            del branch, branches
            model_management.unload_all_models()
            gc.collect()
        shared = BubbaCheckpointLoader.execute(options.checkpoint[0]).result[0]
        shared = BubbaSimplePromptBuilder.execute("a red teapot", "", cleanup=True, dedupe=True, pipe=shared).result[0]
        branches = BubbaModelCompareLoader.execute(
            options.checkpoint[0], "None", options.checkpoint[-1], "None", replace_clip=False, replace_vae=False, pipe=shared
        ).result[:4]
        assert branches[0].clip is shared.clip and branches[2].clip is shared.clip
        assert branches[0].vae is shared.vae and branches[2].vae is shared.vae
        assert branches[0].positive is shared.positive
        overridden = BubbaModelComponentsOverride.execute(branches[2], clip_skip=1).result[0]
        assert overridden.clip is not shared.clip and overridden.vae is shared.vae
        assert overridden.positive is None and overridden.negative is None
        assert branches[0].positive is shared.positive
        generate(overridden, "per-branch CLIP override after shared-component compare loader")
        del shared, branches, overridden
        model_management.unload_all_models()
        gc.collect()
    for checkpoint in options.checkpoint:
        pipe = BubbaCheckpointLoader.execute(checkpoint).result[0]
        generate(pipe, checkpoint)
        del pipe
        model_management.unload_all_models()
        gc.collect()
    if options.diffusion:
        if not options.clip or not options.vae:
            raise ValueError("Diffusion testing requires explicit --clip and --vae fixtures")
        pipe = BubbaModelComponentsOverride.execute(
            BubbaPipe(), clip_name=options.clip, vae_name=options.vae, clip_type=options.clip_type, clip_device="cpu"
        ).result[0]
        pipe = BubbaDiffusionModelLoader.execute(options.diffusion, pipe=pipe).result[0]
        generate(pipe, options.diffusion)
        del pipe
        model_management.unload_all_models()
