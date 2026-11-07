import torch

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.watermark import BubbaWatermark, _tile_positions


def _run(**kwargs):
    args = dict(enabled=True, anchor="top_left", image_scale=1.0, alpha=1.0, x_offset=0, y_offset=0)
    args.update(kwargs)
    return BubbaWatermark.execute(pipe=BubbaPipe(image=torch.zeros(1, 64, 128, 3)), **args).result[1]


def test_text_watermark_draws_pixels():
    image = _run(text="HI", text_size=24)
    assert image.shape == (1, 64, 128, 3) and image[0, :32, :48].max() > 0.5 and image[0, 40:, 80:].max() == 0


def test_no_watermark_and_no_text_is_a_no_op():
    assert _run(text="  ").max() == 0


def test_tiling_covers_the_image_and_respects_offset():
    positions = _tile_positions(100, 60, 20, 10, 10, 0, 0)
    assert (0, 0) in positions and (90, 40) in positions and all(x < 100 and y < 60 for x, y in positions)
    shifted = _tile_positions(100, 60, 20, 10, 10, 5, 0)
    assert min(x for x, _ in shifted) == 5 - 30
    tiled = _run(text="X", text_size=16, tile=True, tile_spacing=8)
    single = _run(text="X", text_size=16)
    assert tiled.sum() > single.sum() * 4


def test_rotation_keeps_text_visible():
    assert _run(text="HI", text_size=24, rotation=90.0).max() > 0.5
