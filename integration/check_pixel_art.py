"""Deterministic visual fixtures and bounded pixel-art algorithm smoke checks."""

import os
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [os.environ.get("COMFY_ROOT", str(ROOT.parents[1])), str(ROOT)]
sys.argv = [sys.argv[0], "--cpu"]

import numpy as np
import torch
from PIL import Image, ImageDraw
from src.bubba_nodes.nodes.pixel_art import (
    BubbaPixelArtCleanup,
    BubbaPaletteExtract,
    BubbaPaletteApply,
    BubbaDitherPattern,
)
from src.bubba_nodes.utils.pixel_art import apply_palette, extract_palette

rng = np.random.default_rng(42)
sample = rng.integers(0, 256, (16, 16, 3), dtype=np.uint8)
for count in range(1, 257):
    palette = extract_palette([sample], count)
    mapped = apply_palette(sample, palette)
    assert len(palette) <= count
    assert set(map(tuple, mapped.reshape(-1, 3))).issubset(set(map(tuple, palette)))
print("PASS all 256 palette sizes: bounded output membership")

large = rng.integers(0, 256, (2, 512, 512, 3), dtype=np.uint8)
tracemalloc.start()
start = time.monotonic()
palette = extract_palette(large, 256)
for item in large:
    apply_palette(item, palette)
elapsed = time.monotonic() - start
_, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()
assert peak < 96 * 1024 * 1024, peak
assert elapsed < 60, elapsed
print(f"PASS 2x512x512/256 colors: {elapsed:.2f}s, tracked allocation peak {peak / 1024**2:.1f} MiB")

y, x = np.indices((64, 64))
rgb = np.stack([x / 63, y / 63, ((x // 8 + y // 8) % 2) * 0.5 + 0.25], axis=-1)
alpha = np.where(x < 8, 0, 0.73123456789)[..., None]
source = torch.from_numpy(np.concatenate([rgb, alpha], axis=-1)[None]).float()
cleanup = BubbaPixelArtCleanup.execute(image=source, pixel_size=4, output_scale=4).result[1]
extracted = BubbaPaletteExtract.execute(image=source, colors=8)
palette = extracted.result[2]
applied = BubbaPaletteApply.execute(image=source, palette=palette).result[1]
dither = BubbaDitherPattern.execute(image=source, palette=palette, method="Ordered").result[1]
assert torch.equal(applied[..., 3], source[..., 3])
assert torch.equal(dither[..., 3], source[..., 3])
samples = [
    ("Source", source),
    ("Cleanup", cleanup),
    ("Extract swatches", extracted.result[1]),
    ("Apply palette", applied),
    ("Ordered dither", dither),
]
sheet = Image.new("RGB", (5 * 192, 220), "#333333")
draw = ImageDraw.Draw(sheet)
for index, (label, image) in enumerate(samples):
    array = np.rint(image[0].numpy() * 255).astype(np.uint8)
    preview = Image.fromarray(array).convert("RGBA").resize((192, 192), Image.Resampling.NEAREST)
    sheet.paste(preview, (index * 192, 24), preview)
    draw.text((index * 192 + 5, 5), label, fill="white")
path = ROOT / ".test_tmp" / "pixel_art_visual.png"
path.parent.mkdir(exist_ok=True)
sheet.save(path)
print(f"Visual fixture: {path}")
