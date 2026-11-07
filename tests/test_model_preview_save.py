import pytest
import os
import stat
import torch
from PIL import Image

import src.bubba_nodes.nodes.model_preview_save as preview_save_module
from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.model_preview_save import BubbaSaveModelPreview


def _image(width=8, height=6, value=0.5):
    return torch.full((1, height, width, 3), value, dtype=torch.float32)


@pytest.mark.skipif(os.name != "nt", reason="Windows read-only target contract")
def test_read_only_preview_preserves_existing_bytes(monkeypatch, tmp_path):
    model = tmp_path / "model.safetensors"
    model.write_bytes(b"fixture")
    target = model.with_suffix(".preview.png")
    target.write_bytes(b"original preview")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda *_: str(model))
    target.chmod(stat.S_IREAD)
    try:
        with pytest.raises(PermissionError):
            BubbaSaveModelPreview.execute(ckpt_name=model.name, image=_image(), overwrite_current=True)
        assert target.read_bytes() == b"original preview"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["model.preview.png", "model.safetensors"]
    finally:
        target.chmod(stat.S_IREAD | stat.S_IWRITE)


@pytest.fixture(autouse=True)
def configured_model_root(monkeypatch, tmp_path):
    monkeypatch.setattr(preview_save_module, "get_folder_paths", lambda _: [tmp_path])


def test_invalid_pixels_do_not_delete_existing_preview(monkeypatch, tmp_path):
    model = tmp_path / "model.safetensors"
    model.write_text("model")
    preview = model.with_suffix(".preview.jpg")
    preview.write_bytes(b"original")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda *_: str(model))
    with pytest.raises(ValueError, match="SDR"):
        BubbaSaveModelPreview.execute(ckpt_name=model.name, image=_image(value=2), overwrite_current=True)
    assert preview.read_bytes() == b"original"


def test_model_outside_configured_roots_is_rejected(monkeypatch, tmp_path):
    model = tmp_path / "model.safetensors"
    model.write_text("model")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda *_: str(model))
    monkeypatch.setattr(preview_save_module, "get_folder_paths", lambda _: [tmp_path / "other"])
    with pytest.raises(ValueError, match="configured model directory"):
        BubbaSaveModelPreview.execute(ckpt_name=model.name, image=_image())


def test_save_model_preview_uses_pipe_image_and_checkpoint_path(monkeypatch, tmp_path):
    model_path = tmp_path / "models" / "example.safetensors"
    model_path.parent.mkdir()
    model_path.write_text("model")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda folder, name: str(model_path))
    source = BubbaPipe(image=_image(value=0.25))

    result = BubbaSaveModelPreview.execute(model_folder="checkpoints", ckpt_name="models/example.safetensors", pipe=source)
    pipe, preview_path, info = result.result

    assert pipe.image is source.image
    assert preview_path == str(model_path.with_suffix(".preview.png"))
    assert "Model folder: checkpoints" in info
    with Image.open(preview_path) as saved:
        assert saved.size == (8, 6)
        assert saved.mode == "RGB"


def test_save_model_preview_uses_diffusion_model_selector(monkeypatch, tmp_path):
    model_path = tmp_path / "Flux" / "example.safetensors"
    model_path.parent.mkdir()
    model_path.write_text("model")
    calls = {}
    monkeypatch.setattr(
        preview_save_module, "get_full_path_or_raise", lambda folder, name: calls.update(folder=folder, name=name) or str(model_path)
    )

    result = BubbaSaveModelPreview.execute(
        model_folder="diffusion_models",
        diffusion_model_name="Flux/example.safetensors",
        image=_image(),
    )

    assert calls == {"folder": "diffusion_models", "name": "Flux/example.safetensors"}
    assert result.result[1] == str(model_path.with_suffix(".preview.png"))


def test_save_model_preview_refuses_existing_preview_without_overwrite(monkeypatch, tmp_path):
    model_path = tmp_path / "example.safetensors"
    model_path.write_text("model")
    existing_preview = tmp_path / "example.preview.jpg"
    existing_preview.write_text("old")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda folder, name: str(model_path))

    with pytest.raises(FileExistsError, match="overwrite_current"):
        BubbaSaveModelPreview.execute(ckpt_name="example.safetensors", image=_image())

    assert existing_preview.read_text() == "old"


def test_save_model_preview_requires_non_none_active_model_selection(monkeypatch):
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda _folder, _name: pytest.fail("No model path should resolve"))

    with pytest.raises(ValueError, match="selected checkpoint or diffusion model"):
        BubbaSaveModelPreview.execute(model_folder="diffusion_models", diffusion_model_name="None", image=_image())


def test_save_model_preview_overwrites_existing_preview_candidates(monkeypatch, tmp_path):
    model_path = tmp_path / "example.safetensors"
    model_path.write_text("model")
    stale_preview = tmp_path / "example.preview.jpg"
    stale_preview.write_text("old")
    monkeypatch.setattr(preview_save_module, "get_full_path_or_raise", lambda folder, name: str(model_path))

    result = BubbaSaveModelPreview.execute(ckpt_name="example.safetensors", overwrite_current=True, image=_image(value=0.75))

    assert not stale_preview.exists()
    assert result.result[1] == str(tmp_path / "example.preview.png")
    assert (tmp_path / "example.preview.png").exists()


def test_save_model_preview_schema_is_pipe_supported_output_node():
    schema = BubbaSaveModelPreview.GET_SCHEMA()

    assert [item.id for item in schema.inputs] == [
        "pipe",
        "image",
        "ckpt_name",
        "diffusion_model_name",
        "model_folder",
        "overwrite_current",
    ]
    assert [item.id for item in schema.outputs] == ["pipe", "preview_path", "info"]
    assert schema.is_output_node is True
    inputs = {item.id: item for item in schema.inputs}
    for name in ("ckpt_name", "diffusion_model_name"):
        assert inputs[name].options[0] == "None"
        assert inputs[name].default == "None"
