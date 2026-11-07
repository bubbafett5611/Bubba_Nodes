from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import torch

from src.bubba_nodes.compat import core_nodes
from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.pixel_art import BubbaPaletteExtract, BubbaPaletteApply, BubbaDitherPattern
from src.bubba_nodes.utils.checkpoint_merge import binary_merge_state_dict, validate_merge_metadata
from src.bubba_nodes.utils.prompting import encode_conditioning
from src.bubba_nodes.nodes.save_image import BubbaSaveImage


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.1, 1.1])
def test_pixel_art_rejects_non_sdr(value):
    with pytest.raises(ValueError, match="SDR"):
        BubbaPaletteExtract.execute(image=torch.full((1, 1, 1, 3), value))


def test_tiny_positive_alpha_still_contributes_to_palette():
    image = torch.tensor([[[[1.0, 0.0, 0.0, 0.00001], [0.0, 1.0, 0.0, 0.0]]]])
    assert BubbaPaletteExtract.execute(image=image).result[2] == [[255, 0, 0]]


def test_fractional_palette_values_are_not_truncated():
    with pytest.raises(ValueError, match="integers"):
        BubbaPaletteApply.execute(image=torch.zeros(1, 1, 1, 3), palette=[[1.5, 0, 0]])


@pytest.mark.parametrize("node,kwargs", [(BubbaPaletteApply, {"palette": [[0, 0, 0]], "strength": 0}), (BubbaDitherPattern, {"amount": 0})])
def test_explicit_replacement_cannot_carry_unrelated_latent_or_mask(node, kwargs):
    source = BubbaPipe(image=torch.zeros(1, 2, 2, 3), mask=torch.ones(1, 2, 2), latent={"samples": 1})
    replacement = torch.ones(1, 2, 2, 3)
    pipe = node.execute(pipe=source, image=replacement, **kwargs).result[0]
    assert pipe.image is replacement and pipe.mask is None and pipe.latent is None


def test_encoding_errors_are_not_disguised_as_empty_conditioning():
    class BrokenClip:
        def tokenize(self, text):
            raise TypeError("broken tokenizer")

    with pytest.raises(RuntimeError, match="CLIP prompt encoding") as error:
        encode_conditioning(BrokenClip(), "(portrait:1.2)")
    assert isinstance(error.value.__cause__, TypeError)


@pytest.mark.parametrize("dimensions,shape", [(2, (2, 16, 8, 8)), (3, (2, 16, 1, 8, 8))])
def test_model_latent_geometry(dimensions, shape):
    fmt = SimpleNamespace(latent_dimensions=dimensions, spacial_downscale_ratio=8, latent_channels=16, fix_empty_latent=lambda x: x)
    model = SimpleNamespace(get_model_object=lambda _: fmt)
    assert core_nodes.empty_image_latent(model, 64, 64, 2)["samples"].shape == shape


@pytest.mark.parametrize("state", [{"weight_scale": torch.ones(2)}, {"weight": torch.ones(3)}, {"different": torch.ones(2)}])
def test_incompatible_merge_rejected(state):
    with pytest.raises(ValueError):
        binary_merge_state_dict({"weight": torch.ones(2)}, state, 0.5)


def test_supported_float_merge():
    result, _ = binary_merge_state_dict({"weight": torch.zeros(2)}, {"weight": torch.ones(2)}, 0.25)
    assert torch.equal(result["weight"], torch.full((2,), 0.25))


def test_ordinary_vae_quant_convolution_is_not_packed_quantization():
    state = {"first_stage_model.post_quant_conv.bias": torch.ones(2)}
    result, _ = binary_merge_state_dict(state, state, 0.5)
    assert torch.equal(result["first_stage_model.post_quant_conv.bias"], torch.ones(2))


def test_unchanged_ema_counter_is_not_interpolated():
    state = {"weight": torch.ones(2), "model_ema.num_updates": torch.tensor(float("inf"))}
    result, _ = binary_merge_state_dict(state, state, 0.5)
    assert result["model_ema.num_updates"] is state["model_ema.num_updates"]


def test_identical_packed_integer_weights_cannot_be_merged():
    state = {"weight": torch.ones(2, dtype=torch.uint8)}
    with pytest.raises(ValueError, match="packed"):
        binary_merge_state_dict(state, state, 0.5)


def test_merge_configuration_is_checked_even_when_shapes_match():
    with pytest.raises(ValueError, match="configuration differs"):
        validate_merge_metadata({"config": '{"heads": 8}'}, {"config": '{"heads": 16}'})
    with pytest.raises(ValueError, match="Quantized"):
        validate_merge_metadata({"quantization": "fp8"}, {"quantization": "fp8"})
    validate_merge_metadata({"config": '{"heads":8}'}, {"config": '{ "heads": 8 }'})


def test_clip_options_follow_core_schema(monkeypatch):
    loader = SimpleNamespace(INPUT_TYPES=lambda: {"required": {"type": (["new_family"],)}})
    monkeypatch.setattr(core_nodes, "_nodes", lambda: SimpleNamespace(CLIPLoader=loader))
    assert core_nodes.clip_types() == ["new_family"]


@pytest.mark.parametrize("dtype", [torch.float64, torch.bfloat16])
def test_dither_preserves_exact_alpha(dtype):
    image = torch.full((1, 2, 2, 4), 0.1234567890123, dtype=dtype)
    result = BubbaDitherPattern.execute(image=image, mode="Pattern texture").result[1]
    assert torch.equal(result[..., 3], image[..., 3])


@pytest.mark.parametrize("kwargs", [{"pattern_scale": 1.5}, {"pattern_scale": True}, {"levels": True}, {"colors": 2.5}])
def test_dither_rejects_invalid_integer_controls(kwargs):
    with pytest.raises(ValueError, match="integer"):
        BubbaDitherPattern.execute(image=torch.zeros(1, 2, 2, 3), **kwargs)


@pytest.mark.parametrize(
    "mask", [torch.tensor([[float("nan")]]), torch.ones(1, 1) * 2, torch.zeros(1, 1, dtype=torch.int64), torch.empty(0, 0)]
)
def test_dither_rejects_invalid_custom_masks(mask):
    with pytest.raises(ValueError, match="pattern"):
        BubbaDitherPattern.execute(image=torch.zeros(1, 2, 2, 3), mode="Pattern texture", pattern="Custom", custom_pattern=mask)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1.0, 2.0])
def test_save_png_rejects_silent_clipping(value):
    with pytest.raises(ValueError):
        BubbaSaveImage.execute(image=torch.full((1, 2, 2, 3), value))


def test_avif_alpha_is_rejected_before_writing():
    with pytest.raises(ValueError, match="does not support alpha"):
        BubbaSaveImage.execute(image=torch.ones(1, 64, 64, 4), file_format="avif", bit_depth="8-bit YUV420")


def test_out_of_memory_during_encoding_reaches_comfy_unwrapped():
    class OomClip:
        def tokenize(self, text):
            raise torch.cuda.OutOfMemoryError("out of memory")

    with pytest.raises(torch.cuda.OutOfMemoryError):
        encode_conditioning(OomClip(), "portrait")


def test_merge_stats_count_blended_and_copied_tensors():
    from src.bubba_nodes.utils.checkpoint_merge import triple_merge_state_dict

    state = {"weight": torch.ones(2), "position_ids": torch.arange(2), "model_ema.num_updates": torch.tensor(5.0)}
    merged, stats = triple_merge_state_dict(state, state, state, 1.0)
    assert stats == {"merged_tensors": 1, "copied_tensors": 2}
    assert merged["position_ids"] is state["position_ids"]


def test_apply_clip_skip_records_only_applied_skip():
    from src.bubba_nodes.utils.prompting import apply_clip_skip

    assert apply_clip_skip(None, 2) == (None, 0)
    clip = MagicMock()
    result, applied = apply_clip_skip(clip, 2)
    clip.clone.return_value.clip_layer.assert_called_once_with(-2)
    assert result is clip.clone.return_value and applied == 2


def test_eight_bit_conversion_rounds_instead_of_truncating():
    from src.bubba_nodes.utils.image_ops import tensor_sample_to_pil

    pixels = torch.tensor([[[0.999, 0.5 / 255, 0.6 / 255]]])
    assert tensor_sample_to_pil(pixels).getpixel((0, 0)) == (255, 0, 1)


def test_watermark_drops_latent_but_keeps_matching_mask():
    from src.bubba_nodes.models import BubbaPipe
    from src.bubba_nodes.nodes import BubbaWatermark

    image, mask = torch.zeros(1, 8, 8, 3), torch.zeros(1, 8, 8)
    pipe = BubbaPipe(image=image, mask=mask, latent={"samples": torch.zeros(1, 4, 1, 1)})
    edited = BubbaWatermark.execute(
        watermark=torch.ones(1, 2, 2, 3), enabled=True, anchor="top_left", image_scale=1.0, alpha=1.0, x_offset=0, y_offset=0, pipe=pipe
    ).result[0]
    assert edited.latent is None and edited.mask is mask
    untouched = BubbaWatermark.execute(
        watermark=torch.ones(1, 2, 2, 3), enabled=False, anchor="top_left", image_scale=1.0, alpha=1.0, x_offset=0, y_offset=0, pipe=pipe
    ).result[0]
    assert untouched.latent is pipe.latent
    replaced = BubbaWatermark.execute(
        watermark=torch.ones(1, 2, 2, 3),
        enabled=False,
        anchor="top_left",
        image_scale=1.0,
        alpha=1.0,
        x_offset=0,
        y_offset=0,
        pipe=pipe,
        image=torch.ones(1, 8, 8, 3),
    ).result[0]
    assert replaced.latent is None and replaced.mask is None


def test_combo_loader_skips_bundled_components_it_replaces(monkeypatch):
    import src.bubba_nodes.nodes.combo_loader as combo_module
    from src.bubba_nodes.nodes import BubbaComboLoader

    loader = MagicMock(return_value=("MODEL", None, None))
    monkeypatch.setattr(combo_module, "load_checkpoint_components", loader)
    monkeypatch.setattr(combo_module, "load_clip", MagicMock(return_value="CLIP"))
    monkeypatch.setattr(combo_module, "load_vae", MagicMock(return_value="VAE"))
    result = BubbaComboLoader.execute("model.safetensors", "te.safetensors", "vae.safetensors", "stable_diffusion", 0)
    loader.assert_called_once_with("model.safetensors", output_clip=False, output_vae=False)
    assert tuple(result)[3:5] == ("CLIP", "VAE")
