import pytest
import torch

import src.bubba_nodes.nodes.diffusion_model_loader as diffusion_module
from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes.diffusion_model_loader import (
    BubbaDiffusionComboLoader,
    BubbaDiffusionModelCompareLoader,
    BubbaDiffusionModelLoader,
)


class _Clip:
    def __init__(self, name):
        self.name = name
        self.layer = None

    def clone(self):
        return _Clip(f"{self.name}:clone")

    def clip_layer(self, layer):
        self.layer = layer


def test_diffusion_model_loader_updates_pipe_and_metadata(monkeypatch):
    monkeypatch.setattr(diffusion_module, "load_diffusion_model", lambda name, dtype: f"model:{name}:{dtype}")

    result = BubbaDiffusionModelLoader.execute("Flux\\my_model.safetensors", weight_dtype="fp8_e4m3fn")
    pipe, metadata, model, diffusion_model_name = result.result

    assert model == "model:Flux\\my_model.safetensors:fp8_e4m3fn"
    assert pipe.model == model
    assert metadata.model_name == "my_model"
    assert pipe.metadata.model_name == "my_model"
    assert diffusion_model_name == "Flux\\my_model.safetensors"


def test_diffusion_combo_loader_loads_external_clip_and_vae(monkeypatch):
    loaded_clip = _Clip("clip")
    calls = {}
    monkeypatch.setattr(diffusion_module, "load_diffusion_model", lambda name, dtype: calls.update(model=(name, dtype)) or "MODEL")
    monkeypatch.setattr(
        diffusion_module, "load_clip", lambda name, clip_type, device: calls.update(clip=(name, clip_type, device)) or loaded_clip
    )
    monkeypatch.setattr(diffusion_module, "load_vae", lambda name: calls.update(vae=name) or "VAE")

    result = BubbaDiffusionComboLoader.execute(
        "qwen_image.safetensors",
        "qwen_clip.safetensors",
        "qwen_vae.safetensors",
        "qwen_image",
        2,
        weight_dtype="default",
        clip_device="cpu",
    )
    pipe, metadata, model, clip, vae, diffusion_model_name = result.result

    assert calls == {
        "model": ("qwen_image.safetensors", "default"),
        "clip": ("qwen_clip.safetensors", "qwen_image", "cpu"),
        "vae": "qwen_vae.safetensors",
    }
    assert model == "MODEL"
    assert clip.name == "clip:clone" and clip.layer == -2
    assert vae == "VAE"
    assert pipe.clip is clip and pipe.vae == "VAE"
    assert metadata.clip_skip == 2
    assert (metadata.clip_name, metadata.vae_name) == ("qwen_clip.safetensors", "qwen_vae.safetensors")
    assert diffusion_model_name == "qwen_image.safetensors"


def test_diffusion_combo_loader_can_preserve_pipe_components(monkeypatch):
    monkeypatch.setattr(diffusion_module, "load_diffusion_model", lambda name, dtype: f"model:{name}:{dtype}")
    source = BubbaPipe(clip="pipe-clip", vae="pipe-vae", metadata=BubbaMetadata(seed=9))

    result = BubbaDiffusionComboLoader.execute("wan.safetensors", "None (load model only)", "None (load model only)", "wan", 0, pipe=source)
    pipe, metadata, model, clip, vae, _name = result.result

    assert model == "model:wan.safetensors:default"
    assert clip == "pipe-clip"
    assert vae == "pipe-vae"
    assert pipe.metadata.seed == 9
    assert metadata.model_name == "wan"
    assert (metadata.clip_name, metadata.vae_name) == ("", "")


def test_diffusion_compare_loader_loads_four_independent_pipes(monkeypatch):
    loads = []

    def load_diffusion_model(name, dtype):
        loads.append((name, dtype))
        return f"model:{name}:{dtype}"

    monkeypatch.setattr(diffusion_module, "load_diffusion_model", load_diffusion_model)
    source = BubbaPipe(clip="clip", vae="vae", positive="positive", negative="negative", latent={"samples": torch.zeros((1, 4, 8, 8))})

    result = BubbaDiffusionModelCompareLoader.execute(
        "one.safetensors", "two.ckpt", "folder/three.safetensors", "four.safetensors", weight_dtype="fp8_e5m2", pipe=source
    )
    pipes = result.result[:4]

    assert loads == [
        ("one.safetensors", "fp8_e5m2"),
        ("two.ckpt", "fp8_e5m2"),
        ("folder/three.safetensors", "fp8_e5m2"),
        ("four.safetensors", "fp8_e5m2"),
    ]
    assert [pipe.metadata.model_name for pipe in pipes] == ["one", "two", "three", "four"]
    assert all(pipe.clip == "clip" and pipe.vae == "vae" for pipe in pipes)
    assert all(pipe.positive == "positive" and pipe.negative == "negative" for pipe in pipes)
    assert pipes[0].latent["samples"] is not pipes[1].latent["samples"]


def test_diffusion_compare_loader_requires_one_selected_model(monkeypatch):
    monkeypatch.setattr(diffusion_module, "load_diffusion_model", lambda _name, _dtype: pytest.fail("No model should load"))
    with pytest.raises(ValueError, match="at least one selected model"):
        BubbaDiffusionModelCompareLoader.execute("None", "None", "None", "None")


def test_diffusion_loader_schemas_match_checkpoint_style():
    assert [item.id for item in BubbaDiffusionModelLoader.GET_SCHEMA().outputs] == [
        "pipe",
        "metadata",
        "model",
        "diffusion_model_name",
    ]
    assert [item.id for item in BubbaDiffusionComboLoader.GET_SCHEMA().outputs] == [
        "pipe",
        "metadata",
        "model",
        "clip",
        "vae",
        "diffusion_model_name",
    ]
    assert [item.id for item in BubbaDiffusionModelCompareLoader.GET_SCHEMA().outputs] == [
        "pipe_1",
        "pipe_2",
        "pipe_3",
        "pipe_4",
        "info",
    ]
