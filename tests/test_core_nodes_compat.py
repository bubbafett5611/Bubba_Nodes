import types
from unittest.mock import MagicMock

import pytest

from src.bubba_nodes.compat import core_nodes


def test_checkpoint_load_delegates_without_private_cache_mutation(monkeypatch):
    loader = MagicMock()
    loader.load_checkpoint.return_value = ("MODEL", "CLIP", "VAE")
    nodes = types.SimpleNamespace(CheckpointLoaderSimple=MagicMock(return_value=loader))
    monkeypatch.setattr(core_nodes, "_nodes", lambda: nodes)

    assert core_nodes.load_checkpoint("example.safetensors") == ("MODEL", "CLIP", "VAE")
    loader.load_checkpoint.assert_called_once_with("example.safetensors")


def test_checkpoint_load_does_not_mask_unrelated_attribute_error(monkeypatch):
    loader = MagicMock()
    loader.load_checkpoint.side_effect = AttributeError("unrelated")
    nodes = types.SimpleNamespace(CheckpointLoaderSimple=MagicMock(return_value=loader))
    monkeypatch.setattr(core_nodes, "_nodes", lambda: nodes)

    with pytest.raises(AttributeError, match="unrelated"):
        core_nodes.load_checkpoint("example.safetensors")

    loader.load_checkpoint.assert_called_once_with("example.safetensors")


def test_diffusion_model_load_uses_unet_loader(monkeypatch):
    loader = MagicMock()
    loader.load_unet.return_value = ("MODEL",)
    nodes = types.SimpleNamespace(UNETLoader=MagicMock(return_value=loader))
    monkeypatch.setattr(core_nodes, "_nodes", lambda: nodes)

    assert core_nodes.load_diffusion_model("example.safetensors", "fp8_e5m2") == "MODEL"
    loader.load_unet.assert_called_once_with("example.safetensors", "fp8_e5m2")
