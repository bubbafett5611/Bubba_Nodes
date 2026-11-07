import numpy as np
import pytest
import torch

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes.pixel_art import BubbaPixelArtCleanup, BubbaPaletteExtract, BubbaPaletteApply
from src.bubba_nodes.nodes.pixel_art import BubbaDitherPattern
from src.bubba_nodes.utils.pixel_art import detect_grid, sample_grid


def test_known_grid_detection_and_reconstruction():
    rng = np.random.default_rng(7)
    original = rng.integers(0, 256, (12, 16, 3), dtype=np.uint8)
    enlarged = np.repeat(np.repeat(original, 4, 0), 4, 1)
    size, x, y, _ = detect_grid(enlarged)
    assert (size, x, y) == (4, 0, 0)
    assert np.array_equal(sample_grid(enlarged, size, x, y), original)


def test_flat_and_tiny_images_have_safe_auto_fallback():
    for shape in [(1, 1, 3), (32, 48, 4)]:
        assert detect_grid(np.zeros(shape, dtype=np.uint8))[:3] == (1, 0, 0)


def test_grid_offset_recovers_shifted_blocks():
    rng = np.random.default_rng(7)
    original = rng.integers(0, 256, (12, 16, 3), dtype=np.uint8)
    enlarged = np.repeat(np.repeat(original, 4, 0), 4, 1)
    shifted = np.pad(enlarged, ((1, 0), (2, 0), (0, 0)), mode="edge")
    size, x, y, _ = detect_grid(shifted)
    assert (size, x, y) == (4, 2, 1)
    assert np.array_equal(sample_grid(shifted, size, x, y)[:12, :16], original)


def test_cleanup_batch_pipe_and_stale_state():
    images = torch.rand(2, 13, 19, 4)
    metadata = BubbaMetadata(seed=23)
    pipe = BubbaPipe(image=images, metadata=metadata, latent={"samples": 1}, mask=torch.ones(2, 13, 19))
    result = BubbaPixelArtCleanup.execute(pipe=pipe, pixel_size=4, output_scale=2, reduce_colors=True, colors=4)
    updated, image, _ = result.result
    assert image.shape == (2, 8, 10, 4)
    assert updated.image is image and updated.metadata is metadata
    assert updated.latent is None and updated.mask is None
    expected_alpha = np.stack([sample_grid(sample, 4, upscale=2) for sample in images[..., 3:4].numpy()])
    assert np.array_equal(image[..., 3:4].numpy(), expected_alpha)
    assert len(np.unique(image[..., :3].numpy().reshape(-1, 3), axis=0)) <= 4


def test_extract_shared_palette_excludes_transparent_pixels():
    image = torch.tensor([[[[1.0, 0, 0, 1], [0, 1, 0, 0]]], [[[0.0, 0, 1, 1], [0, 1, 0, 0]]]])
    result = BubbaPaletteExtract.execute(image=image, colors=4)
    pipe, swatches, palette, _ = result.result
    assert pipe.image is image
    assert sorted(palette) == [[0, 0, 255], [255, 0, 0]]
    assert swatches.shape == (1, 24, 48, 4)


@pytest.mark.parametrize("dither", ["None", "Floyd-Steinberg", "Bayer 4x4"])
def test_apply_uses_only_palette_colors_and_preserves_alpha(dither):
    image = torch.rand(2, 9, 11, 4)
    palette = [[20, 30, 40], [200, 210, 220]]
    result = BubbaPaletteApply.execute(palette=palette, image=image, dither=dither)
    output = result.result[1]
    assert torch.equal(image[..., 3], output[..., 3])
    colors = np.rint(output[..., :3].numpy() * 255).astype(int).reshape(-1, 3)
    assert all(list(color) in palette for color in np.unique(colors, axis=0))


def test_zero_strength_and_explicit_image_override():
    original = torch.zeros(1, 2, 2, 3)
    override = torch.rand_like(original)
    result = BubbaPaletteApply.execute(palette=[[255, 255, 255]], pipe=BubbaPipe(image=original), image=override, strength=0)
    assert result.result[0].image is override and result.result[1] is override


def test_invalid_palette_and_empty_batch():
    with pytest.raises(ValueError, match="Palette"):
        BubbaPaletteApply.execute(palette=[], image=torch.ones(1, 2, 2, 3))
    with pytest.raises(ValueError, match="nonempty"):
        BubbaPaletteExtract.execute(image=torch.zeros(0, 2, 2, 3))


def test_schema_socket_order():
    for cls in [BubbaPixelArtCleanup, BubbaPaletteExtract, BubbaPaletteApply]:
        schema = cls.GET_SCHEMA()
        assert [item.id for item in schema.inputs[:2]] == ["pipe", "image"]
        assert [item.io_type for item in schema.outputs[:2]] == ["BUBBA_PIPE", "IMAGE"]


@pytest.mark.parametrize("pattern", ["Bayer", "Halftone", "Checkerboard"])
def test_dither_pattern_preserves_alpha_and_tiles(pattern):
    image = torch.full((2, 16, 16, 4), 0.5)
    image[..., 3] = 0.12345
    mask = torch.ones(2, 16, 16)
    source = BubbaPipe(image=image, mask=mask, latent={"samples": 1}, metadata=BubbaMetadata(seed=77))
    pipe, output, _ = BubbaDitherPattern.execute(
        mode="Uniform levels", pattern_size="4", pipe=source, pattern=pattern, pattern_scale=2
    ).result
    assert pipe.image is output and pipe.mask is mask and pipe.latent is None
    assert pipe.metadata.seed == 77
    assert torch.equal(output[..., 3], image[..., 3])
    assert torch.equal(output[:, :8, :8], output[:, 8:, 8:])
    assert float(output[..., :3].std()) > 0
    assert float(output[..., :3].mean()) == pytest.approx(0.5)


def test_custom_dither_batch_and_zero_amount():
    image = torch.full((2, 3, 5, 3), 0.5)
    masks = torch.tensor([[[0.0, 1.0]], [[0.5, 0.5]]])
    output = BubbaDitherPattern.execute(
        mode="Uniform levels", pattern_size="4", image=image, pattern="Custom", custom_pattern=masks, amount=1
    ).result[1]
    assert output[0, 0, :, 0].tolist() == [1, 0, 1, 0, 1]
    assert torch.count_nonzero(output[1]) == 0
    assert BubbaDitherPattern.execute(mode="Uniform levels", pattern_size="4", image=image, amount=0).result[1] is image
    with pytest.raises(ValueError, match="Connect"):
        BubbaDitherPattern.execute(mode="Uniform levels", pattern_size="4", image=image, pattern="Custom")
    with pytest.raises(ValueError, match="batch"):
        BubbaDitherPattern.execute(
            mode="Uniform levels", pattern_size="4", image=image, pattern="Custom", custom_pattern=torch.zeros(3, 2, 2)
        )


def test_dither_explicit_image_overrides_pipe():
    image = torch.full((1, 4, 4, 3), 0.5)
    pipe = BubbaPipe(image=torch.zeros_like(image))
    output = BubbaDitherPattern.execute(mode="Uniform levels", pattern_size="4", pipe=pipe, image=image).result[1]
    assert float(output.mean()) == pytest.approx(0.5)
    schema = BubbaDitherPattern.GET_SCHEMA()
    assert [item.id for item in schema.inputs[:3]] == ["pipe", "image", "custom_pattern"]


@pytest.mark.parametrize("tone", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_ordered_dither_coverage_matches_tone(tone):
    image = torch.full((1, 16, 16, 3), tone)
    output = BubbaDitherPattern.execute(mode="Uniform levels", pattern_size="4", image=image, levels=2, grayscale=True).result[1]
    assert set(output.unique().tolist()) <= {0.0, 1.0}
    assert float(output.mean()) == pytest.approx(tone)


@pytest.mark.parametrize("pattern", ["Bayer", "Halftone", "Checkerboard"])
@pytest.mark.parametrize("amount", [0.15, 1.0])
def test_dither_quantizes_instead_of_overlaying(pattern, amount):
    image = torch.rand(2, 17, 19, 4)
    output = BubbaDitherPattern.execute(
        mode="Uniform levels", pattern_size="4", image=image, pattern=pattern, amount=amount, levels=4
    ).result[1]
    scaled = output[..., :3] * 3
    assert torch.allclose(scaled, scaled.round(), atol=1e-6)
    assert torch.equal(output[..., 3], image[..., 3])


def test_grayscale_dither_and_custom_endpoints():
    image = torch.rand(1, 8, 8, 3)
    output = BubbaDitherPattern.execute(mode="Uniform levels", pattern_size="4", image=image, levels=4, grayscale=True).result[1]
    assert torch.equal(output[..., 0], output[..., 1])
    assert torch.equal(output[..., 1], output[..., 2])
    endpoints = torch.tensor([[[[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]]])
    output = BubbaDitherPattern.execute(
        mode="Uniform levels", pattern_size="4", image=endpoints, pattern="Custom", custom_pattern=torch.tensor([[[0.0, 1.0]]])
    ).result[1]
    assert torch.equal(output, endpoints)


@pytest.mark.parametrize("method", ["Floyd-Steinberg", "Ordered"])
def test_palette_dither_stays_in_supplied_palette(method):
    image = torch.rand(2, 24, 32, 4)
    palette = [[30, 40, 60], [90, 120, 130], [190, 180, 160], [230, 240, 220]]
    output = BubbaDitherPattern.execute(image=image, palette=palette, method=method).result[1]
    rgb = np.rint(output[..., :3].numpy() * 255).astype(int).reshape(-1, 3)
    assert all(list(color) in palette for color in np.unique(rgb, axis=0))
    assert torch.equal(output[..., 3], image[..., 3])


def test_default_dither_preserves_warm_gradient_better_than_uniform_levels():
    ramp = torch.linspace(0, 1, 128)[None, :, None].repeat(32, 1, 3)
    start = torch.tensor([0.25, 0.12, 0.08])
    end = torch.tensor([0.85, 0.65, 0.45])
    image = (start + ramp * (end - start))[None]
    palette_result = BubbaDitherPattern.execute(image=image).result[1]
    uniform = BubbaDitherPattern.execute(image=image, mode="Uniform levels").result[1]
    assert ((palette_result - image) ** 2).mean() < ((uniform - image) ** 2).mean() / 4
    assert len(torch.unique(palette_result.reshape(-1, 3), dim=0)) <= 16


def test_pattern_texture_is_explicit_and_subtle():
    image = torch.full((1, 16, 16, 4), 0.5)
    output = BubbaDitherPattern.execute(image=image, mode="Pattern texture", amount=0.25).result[1]
    assert float((output[..., :3] - image[..., :3]).abs().max()) <= 0.125
    assert torch.equal(output[..., 3], image[..., 3])


def test_halftone_has_diagonal_periodic_dot_centers():
    from src.bubba_nodes.utils.pixel_art import dither_pattern

    tile = dither_pattern("Halftone", 8)
    low = tile < -0.375
    assert np.array_equal(low, np.roll(np.roll(low, 4, 0), 4, 1))
