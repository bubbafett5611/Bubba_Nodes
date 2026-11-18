import pytest
import torch

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes import xy_sweep
from src.bubba_nodes.nodes.xy_sweep import BubbaXYSweep


class _Vae:
    def decode(self, samples):
        return torch.full((samples.shape[0], 16, 24, 3), 0.5)


@pytest.fixture
def sweep_calls(monkeypatch):
    calls = []

    def fake_ksampler(model, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, *, denoise=1.0):
        calls.append((seed, steps, cfg, sampler_name, scheduler, denoise))
        return (latent,)

    monkeypatch.setattr(xy_sweep, "common_ksampler", fake_ksampler)
    monkeypatch.setattr(xy_sweep, "sampler_names", lambda: ["euler"])
    monkeypatch.setattr(xy_sweep, "scheduler_names", lambda: ["karras"])
    return calls


def _run(**overrides):
    pipe = BubbaPipe(model=object(), vae=_Vae(), positive=[], negative=[], latent={"samples": torch.zeros(1, 4, 2, 3)})
    args = dict(
        seed=1,
        steps=20,
        cfg=8.0,
        sampler_name="euler",
        scheduler="karras",
        denoise=1.0,
        x_axis="cfg",
        x_values="4, 6",
        y_axis="steps",
        y_values="10, 15, 20",
        gap=4,
        font_size=12,
        background="Black",
        pipe=pipe,
    )
    args.update(overrides)
    return BubbaXYSweep.execute(**args)


def test_sweep_samples_every_combination_and_builds_labeled_grid(sweep_calls):
    result = _run()
    assert [(call[1], call[2]) for call in sweep_calls] == [(10, 4.0), (10, 6.0), (15, 4.0), (15, 6.0), (20, 4.0), (20, 6.0)]
    pipe, grid, images, metadata, info = result.result
    assert images.shape == (6, 16, 24, 3)
    assert grid.shape[2] > 2 * 24 and grid.shape[1] > 3 * 16
    assert pipe.image is grid and pipe.latent is None
    assert metadata.notes == info == "XY sweep cfg=4, cfg=6 | steps=10, steps=15, steps=20"


def test_sweep_without_y_axis_is_one_row(sweep_calls):
    _, _, images, _, _ = _run(y_axis="none").result
    assert images.shape[0] == 2 and len(sweep_calls) == 2


def test_sweep_rejects_same_axes_and_unknown_sampler(sweep_calls):
    with pytest.raises(ValueError, match="different"):
        _run(y_axis="cfg")
    with pytest.raises(ValueError, match="Unknown sampler_name"):
        _run(x_axis="sampler_name", x_values="euler, nope")


def test_sweep_limits_image_count(sweep_calls):
    with pytest.raises(ValueError, match="limited"):
        _run(x_values=", ".join(["1"] * 9), y_values=", ".join(["1"] * 9))


class _Clip:
    pass


def test_lora_strength_and_suffix_axes_reencode_prompts(sweep_calls, monkeypatch):
    applied, encoded = [], []

    class _Applier:
        def apply(self, model, clip, name, strength_model, strength_clip):
            applied.append((name, strength_model, strength_clip))
            return model, clip

    monkeypatch.setattr(xy_sweep, "LoraApplier", _Applier)
    monkeypatch.setattr(xy_sweep, "encode_conditioning", lambda clip, text: encoded.append(text) or [text])
    pipe = BubbaPipe(
        model=object(),
        clip=_Clip(),
        vae=_Vae(),
        positive=[],
        negative=[],
        positive_prompt="cat",
        negative_prompt="blur",
        latent={"samples": torch.zeros(1, 4, 2, 3)},
    )
    args = dict(
        seed=1,
        steps=20,
        cfg=8.0,
        sampler_name="euler",
        scheduler="karras",
        denoise=1.0,
        gap=4,
        font_size=12,
        background="Black",
        pipe=pipe,
        sweep_lora="style.safetensors",
        x_axis="lora_strength",
        x_values="0.5, 1",
        y_axis="positive_suffix",
        y_values="red hair | blue eyes, smile",
    )
    result = BubbaXYSweep.execute(**args).result
    assert applied == [("style.safetensors", 0.5, 0.5), ("style.safetensors", 1.0, 1.0)] * 2
    assert encoded[:2] == ["cat, red hair", "blur"] and "cat, blue eyes, smile" in encoded
    assert result[3].notes == "XY sweep lora_strength=0.5, lora_strength=1 | positive_suffix=red hair, positive_suffix=blue eyes, smile"


def test_lora_strength_axis_needs_a_lora(sweep_calls):
    pipe = BubbaPipe(model=object(), clip=_Clip(), vae=_Vae(), positive=[], negative=[], latent={"samples": torch.zeros(1, 4, 2, 3)})
    with pytest.raises(ValueError, match="sweep_lora"):
        _run(pipe=pipe, x_axis="lora_strength", x_values="1", y_axis="none")


def test_sweep_metadata_carries_id_and_axis_labels(sweep_calls):
    metadata = _run().result[3]
    assert len(metadata.sweep_id) == 16
    assert metadata.sweep_x_labels == ["cfg=4", "cfg=6"]
    assert metadata.sweep_y_labels == ["steps=10", "steps=15", "steps=20"]
    assert metadata.sweep_index == -1
    assert _run().result[3].sweep_id != metadata.sweep_id


def test_save_numbers_sweep_cells_but_not_the_sheet(sweep_calls, monkeypatch, tmp_path):
    import src.bubba_nodes.nodes.save_image as save_image_module
    from src.bubba_nodes.nodes.save_image import BubbaSaveImage

    saved = []

    def fake_save(images, prefix, settings, prompt, metadata):
        saved.append((images.shape[0], metadata["bubba_metadata"]["sweep_index"]))
        return {"images": [{"filename": f"cell_{len(saved)}.png", "subfolder": "", "type": "output"}]}

    monkeypatch.setattr("src.bubba_nodes.compat.core_nodes.save_image_advanced", fake_save)
    monkeypatch.setattr(save_image_module, "get_output_directory", lambda: tmp_path)
    _, grid, cells, metadata, _ = _run().result

    result = BubbaSaveImage.execute(image=cells, metadata=metadata, save_prefix="sweep", save_workflow_metadata=False)
    assert saved == [(1, index) for index in range(6)]
    assert len(result.ui["images"]) == 6

    saved.clear()
    BubbaSaveImage.execute(image=grid, metadata=metadata, save_prefix="sweep", save_workflow_metadata=False)
    assert saved == [(1, -1)]
