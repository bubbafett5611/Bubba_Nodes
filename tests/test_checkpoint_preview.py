from pathlib import Path
import pytest

import src.bubba_nodes.server.checkpoint_preview as preview_module


def test_preview_model_path_resolves_diffusion_models_folder(monkeypatch, tmp_path):
    model_path = tmp_path / "Flux" / "example.safetensors"
    model_path.parent.mkdir()
    model_path.write_text("model")

    monkeypatch.setattr(
        preview_module,
        "get_full_path",
        lambda folder, name: model_path if folder == "diffusion_models" and name == "Flux/example.safetensors" else None,
    )
    monkeypatch.setattr(preview_module, "get_folder_paths", lambda _folder: [tmp_path])

    assert preview_module._resolve_preview_model_path("Flux/example.safetensors", "diffusion_models") == model_path


def test_preview_model_path_falls_back_to_checkpoints_for_unknown_type(monkeypatch, tmp_path):
    checkpoint_path = tmp_path / "example.safetensors"
    checkpoint_path.write_text("model")

    monkeypatch.setattr(
        preview_module,
        "get_full_path",
        lambda folder, name: checkpoint_path if folder == "checkpoints" and name == "example.safetensors" else None,
    )
    monkeypatch.setattr(preview_module, "get_folder_paths", lambda _folder: [tmp_path])

    assert preview_module._resolve_preview_model_path("example.safetensors", "bad-folder") == checkpoint_path


def test_preview_candidates_match_diffusion_sidecar_names(tmp_path):
    model_path = tmp_path / "wan.safetensors"

    candidates = preview_module._build_preview_candidates(model_path)

    assert Path(f"{tmp_path}/wan.preview.png") in candidates
    assert Path(f"{tmp_path}/wan.webp") in candidates


def test_preview_sidecar_rejects_real_symlink_escape(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    model = library / "model.safetensors"
    model.write_bytes(b"fixture")
    outside = tmp_path / "private.png"
    outside.write_bytes(b"must not be served")
    preview = model.with_suffix(".preview.png")
    try:
        preview.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"Host cannot create symlinks: {exc}")
    assert not preview_module._safe_sidecar(preview, model)
    assert outside.read_bytes() == b"must not be served"


@pytest.mark.parametrize("content", ["{broken", '{"modelId": NaN}', '{"modelId": Infinity}'])
def test_malformed_model_sidecars_do_not_break_preview_routes(tmp_path, content):
    model = tmp_path / "model.safetensors"
    model.write_bytes(b"fixture")
    model.with_suffix(".civitai.info").write_text(content)
    assert preview_module._resolve_civitai_url(model) is None
