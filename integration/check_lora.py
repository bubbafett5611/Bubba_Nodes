"""Real-core LoRA socket interoperability; explicit local fixtures, no downloads."""

import argparse
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--checkpoint", required=True)
parser.add_argument("--lora", required=True)
options = parser.parse_args()
ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path[:0] = [str(CORE), str(ROOT)]
sys.argv = [sys.argv[0], "--cpu"]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
import nodes
from comfy.weight_adapter.base import WeightAdapterBase
from utils.extra_config import load_extra_path_config
from src.bubba_nodes.nodes.checkpoint_loader import BubbaCheckpointLoader
from src.bubba_nodes.nodes.lora_loader import BubbaLoraLoader
from src.bubba_nodes.nodes.lora_stack import BubbaLoraStack
from src.bubba_nodes.utils.checkpointing import checkpoint_display_name

if (CORE / "extra_model_paths.yaml").exists():
    load_extra_path_config(str(CORE / "extra_model_paths.yaml"))


def equal(left, right):
    if isinstance(left, WeightAdapterBase):
        assert type(left) is type(right)
        equal(vars(left), vars(right))
    elif isinstance(left, torch.Tensor):
        assert isinstance(right, torch.Tensor)
        assert torch.equal(left, right)
    elif isinstance(left, dict):
        assert left.keys() == right.keys()
        for key in left:
            equal(left[key], right[key])
    elif isinstance(left, (tuple, list)):
        assert len(left) == len(right)
        for a, b in zip(left, right):
            equal(a, b)
    else:
        assert left == right


with torch.inference_mode():
    pipe = BubbaCheckpointLoader.execute(options.checkpoint).result[0]
    native = nodes.LoraLoader()
    expected_model, expected_clip = native.load_lora(pipe.model, pipe.clip, options.lora, 0.3, 0.7)
    actual = BubbaLoraLoader.execute(options.lora, 0.3, 0.7, pipe=pipe).result[0]
    assert expected_model.patches, "Fixture must patch the selected MODEL"
    assert expected_clip.patcher.patches, "Fixture must patch the selected CLIP"
    equal(actual.model.patches, expected_model.patches)
    equal(actual.clip.patcher.patches, expected_clip.patcher.patches)

    # Ordinary MODEL/CLIP outputs from Bubba feed core and back again.
    chained_model, chained_clip = native.load_lora(actual.model, actual.clip, options.lora, -0.2, 0.4)
    stack = BubbaLoraStack.execute(
        model=chained_model,
        clip=chained_clip,
        metadata=actual.metadata,
        lora_1_name=options.lora,
        lora_1_strength_model=0.6,
        lora_1_strength_clip=0.1,
        lora_2_name="missing-disabled.safetensors",
        lora_2_enabled=False,
        lora_3_name="missing-zero.safetensors",
        lora_3_enabled=True,
        lora_3_strength_model=0,
        lora_3_strength_clip=0,
    ).result[0]
    expected_model, expected_clip = native.load_lora(chained_model, chained_clip, options.lora, 0.6, 0.1)
    equal(stack.model.patches, expected_model.patches)
    equal(stack.clip.patcher.patches, expected_clip.patcher.patches)
    assert stack.metadata.loras == [checkpoint_display_name(options.lora)] * 2
    assert stack.positive is None and stack.negative is None

    model_only = BubbaLoraLoader.execute(options.lora, 0.3, 0.7, model=pipe.model).result[0]
    clip_only = BubbaLoraLoader.execute(options.lora, 0.3, 0.7, clip=pipe.clip).result[0]
    expected_model, _ = native.load_lora(pipe.model, None, options.lora, 0.3, 0)
    _, expected_clip = native.load_lora(None, pipe.clip, options.lora, 0, 0.7)
    equal(model_only.model.patches, expected_model.patches)
    equal(clip_only.clip.patcher.patches, expected_clip.patcher.patches)
    assert model_only.clip is None and clip_only.model is None
    assert not pipe.model.patches and not pipe.clip.patcher.patches
    print("PASS real core/Bubba LoRA chaining, strengths, model/CLIP-only, disabled slots and provenance")
