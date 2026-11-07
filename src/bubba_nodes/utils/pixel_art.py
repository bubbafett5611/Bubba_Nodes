"""Pixel-grid sampling and palette operations implemented with Pillow/NumPy."""

from typing import cast

import numpy as np
from PIL import Image


def validate_palette(value):
    palette = np.asarray(value)
    if palette.dtype.kind not in "uif":
        raise ValueError("Palette RGB values must be numeric integers.")
    if palette.ndim != 2 or palette.shape[1] != 3 or not 1 <= len(palette) <= 256:
        raise ValueError("Palette must contain 1-256 RGB colors.")
    if not np.isfinite(palette).all() or (palette < 0).any() or (palette > 255).any():
        raise ValueError("Palette RGB values must be finite and between 0 and 255.")
    if not np.equal(palette, np.floor(palette)).all():
        raise ValueError("Palette RGB values must be integers.")
    return palette.astype(np.uint8)


def dither_pattern(pattern, size=4, scale=1, custom=None):
    if isinstance(scale, bool) or not isinstance(scale, (int, np.integer)) or size not in (2, 4, 8, 16) or not 1 <= scale <= 16:
        raise ValueError("Pattern size must be 2, 4, 8, or 16; scale must be 1-16.")
    if pattern == "Custom":
        tile = np.asarray(custom, dtype=np.float32)
        if tile.ndim != 2 or not tile.size or not np.isfinite(tile).all():
            raise ValueError("Custom pattern requires a nonempty, finite MASK.")
        if (tile < 0).any() or (tile > 1).any():
            raise ValueError("Custom pattern MASK must be in [0, 1].")
        tile = tile - 0.5
    elif pattern == "Bayer":
        matrix = np.zeros((1, 1), dtype=np.float32)
        while len(matrix) < size:
            matrix = np.block([[4 * matrix, 4 * matrix + 2], [4 * matrix + 3, 4 * matrix + 1]])
        tile = (matrix + 0.5) / (size * size) - 0.5
    elif pattern == "Halftone":
        y, x = np.indices((size, size))

        # Two periodic dot centers form a square lattice rotated by 45 degrees.
        def distance(cx, cy):
            dx = (x - cx + size / 2) % size - size / 2
            dy = (y - cy + size / 2) % size - size / 2
            return dx * dx + dy * dy

        radius = np.minimum(distance(-0.5, -0.5), distance(size / 2 - 0.5, size / 2 - 0.5))
        ranks = np.argsort(np.argsort(radius.ravel(), kind="stable"), kind="stable").reshape(size, size)
        tile = (ranks + 0.5) / (size * size) - 0.5
    elif pattern == "Checkerboard":
        tile = (np.indices((2, 2)).sum(axis=0) % 2) - 0.5
    else:
        raise ValueError("Unknown dither pattern.")
    return np.repeat(np.repeat(tile, scale, axis=0), scale, axis=1).astype(np.float32)


def extract_palette(batch, colors):
    if isinstance(colors, bool) or not isinstance(colors, (int, np.integer)) or not 1 <= colors <= 256:
        raise ValueError("Colors must be between 1 and 256.")
    samples = []
    # Bound the combined sample allocation, not just each image's contribution.
    selected = np.linspace(0, len(batch) - 1, min(len(batch), 262144), dtype=int)
    per_image = min(65536, max(1, 262144 // max(1, len(selected))))
    for index in selected:
        image = batch[index]
        pixels = image.reshape(-1, image.shape[-1])
        if image.shape[-1] == 4:
            pixels = pixels[pixels[:, 3] > 0]
        # Bound quantization cost while sampling every image deterministically.
        if len(pixels):
            indices = np.linspace(0, len(pixels) - 1, min(len(pixels), per_image), dtype=int)
            samples.append(pixels[indices, :3])
    if not samples:
        return np.zeros((1, 3), dtype=np.uint8)
    pixels = np.concatenate(samples)
    quantized = Image.fromarray(pixels[None, ...]).quantize(colors=int(colors), method=Image.Quantize.MEDIANCUT)
    # A "P" image yields (count, palette index) pairs and has at most 256 colors, so never None.
    entries = sorted(cast("list[tuple[int, int]]", quantized.getcolors()), key=lambda item: (-item[0], item[1]))
    table = np.asarray(quantized.getpalette(), dtype=np.uint8).reshape(-1, 3)
    return table[[index for _, index in entries]]


def apply_palette(image, palette, dither="None", strength=1.0):
    palette = validate_palette(palette)
    if dither not in {"None", "Floyd-Steinberg", "Bayer 4x4"}:
        raise ValueError("Unknown dithering method.")
    if not 0 <= strength <= 1:
        raise ValueError("Strength must be between 0 and 1.")
    rgb = image[..., :3]
    work = rgb.astype(np.float32)
    if dither == "Bayer 4x4":
        bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]])
        threshold = (bayer + 0.5) / 16 - 0.5
        h, w = rgb.shape[:2]
        work += np.tile(threshold, ((h + 3) // 4, (w + 3) // 4))[:h, :w, None] * 64
    if dither == "Floyd-Steinberg":
        pal_image = Image.new("P", (1, 1))
        # Repeat a real color for unused slots; never introduce padding black.
        table = np.concatenate([palette, np.repeat(palette[-1:], 256 - len(palette), axis=0)])
        pal_image.putpalette(table.ravel().tolist())
        mapped = np.asarray(Image.fromarray(rgb).quantize(palette=pal_image, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB"))
    else:
        flat = work.reshape(-1, 3)
        mapped = np.empty_like(rgb).reshape(-1, 3)
        colors = palette.astype(np.float32)
        for start in range(0, len(flat), 4096):
            distances = ((flat[start : start + 4096, None] - colors[None]) ** 2).sum(axis=2)
            mapped[start : start + 4096] = palette[distances.argmin(axis=1)]
        mapped = mapped.reshape(rgb.shape)
    result = image.copy()
    result[..., :3] = np.rint(rgb * (1 - strength) + mapped * strength).clip(0, 255).astype(np.uint8)
    return result


def detect_grid(image):
    work = image[..., :3].astype(np.float32)
    if image.shape[-1] == 4:
        work *= image[..., 3:4] / 255
    profiles = [np.abs(np.diff(work, axis=axis)).mean(axis=2).mean(axis=1 - axis) for axis in (0, 1)]
    votes = []
    for profile in profiles:
        peak = float(profile.max()) if len(profile) else 0
        if peak <= 0:
            continue
        edges = np.flatnonzero(profile > peak * 0.35) + 1
        if len(edges) < 4:
            continue
        gaps = np.diff(edges)
        size = int(np.median(gaps))
        if 2 <= size <= 64 and np.mean(gaps == size) >= 0.7:
            offsets = np.bincount(edges % size, minlength=size)
            votes.append((size, int(offsets.argmax())))
    if len(votes) == 2 and votes[0][0] == votes[1][0]:
        return votes[0][0], votes[1][1], votes[0][1], "Detected regular grid"
    return 1, 0, 0, "No confident regular grid; using pixel size 1"


def sample_grid(image, size, offset_x=0, offset_y=0, upscale=1):
    if any(isinstance(v, bool) or not isinstance(v, (int, np.integer)) for v in (size, offset_x, offset_y, upscale)):
        raise ValueError("Pixel size, offsets, and output scale must be integers.")
    if not 1 <= size <= 64 or not 1 <= upscale <= 16:
        raise ValueError("Pixel size must be 1-64 and output scale 1-16.")
    h, w = image.shape[:2]
    # Fixed output dimensions; offsets shift sampling, with edge clamping.
    xs = np.clip(np.arange((w + size - 1) // size) * size + size // 2 + offset_x, 0, w - 1)
    ys = np.clip(np.arange((h + size - 1) // size) * size + size // 2 + offset_y, 0, h - 1)
    result = image[ys[:, None], xs[None, :]]
    return np.repeat(np.repeat(result, upscale, axis=0), upscale, axis=1)
