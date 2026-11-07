import numpy as np
import torch
from comfy_api.latest import IO

from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.pixel_art import apply_palette, detect_grid, dither_pattern, extract_palette, sample_grid, validate_palette


def _input(pipe, image, *, quantize=True):
    source = BubbaPipe.coerce(pipe)
    image = resolve_pipe_value(image, source.image, "image")
    if not isinstance(image, torch.Tensor) or not image.is_floating_point():
        raise ValueError("Expected a floating-point IMAGE tensor.")
    if image.ndim != 4 or image.shape[-1] not in (3, 4) or any(size == 0 for size in image.shape):
        raise ValueError("Expected a nonempty IMAGE batch with RGB or RGBA channels.")
    if not torch.isfinite(image).all() or torch.any(image < 0) or torch.any(image > 1):
        raise ValueError("Pixel art requires finite SDR pixels in [0, 1]; convert HDR to sRGB first.")
    if source.image is not image:
        source = source.updated(image=image, latent=None, mask=None)
    if not quantize:
        return source, image, None
    batch = np.rint(image.detach().cpu().float().numpy() * 255).astype(np.uint8)
    if image.shape[-1] == 4:
        # Palette visibility must not disappear when small positive alpha rounds to zero.
        batch[..., 3] = np.where(image[..., 3].detach().cpu().float().numpy() > 0, np.maximum(batch[..., 3], 1), 0)
    return source, image, batch


def _output(source, reference, batch):
    image = torch.from_numpy(np.stack(batch).astype(np.float32) / 255).to(device=reference.device, dtype=reference.dtype)
    resized = tuple(image.shape[1:3]) != tuple(reference.shape[1:3])
    # Edited pixels no longer correspond to the previous latent or a resized mask.
    pipe = source.updated(image=image, latent=None, mask=None if resized else source.mask)
    return pipe, image


def _image_inputs():
    return [IO.Custom("BUBBA_PIPE").Input("pipe", optional=True), IO.Image.Input("image", optional=True)]


def _outputs():
    return [IO.Custom("BUBBA_PIPE").Output("pipe"), IO.Image.Output("image")]


class BubbaPixelArtCleanup(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="BubbaPixelArtCleanup",
            display_name="Bubba Pixel Art Cleanup",
            category="Bubba Nodes/Image/Pixel Art",
            description="Samples a pixel grid, optionally reduces colors, and enlarges by an integer scale. Auto detection uses the first image's grid for the whole batch.",
            inputs=[
                *_image_inputs(),
                IO.Int.Input("output_scale", default=1, min=1, max=16),
                IO.Int.Input("pixel_size", default=4, min=1, max=64),
                IO.Int.Input("colors", default=16, min=1, max=256),
                IO.Combo.Input("grid_mode", options=["Manual", "Auto"], default="Manual"),
                IO.Int.Input("offset_x", default=0, min=-63, max=63),
                IO.Int.Input("offset_y", default=0, min=-63, max=63),
                IO.Boolean.Input("reduce_colors", default=False),
            ],
            outputs=[*_outputs(), IO.String.Output("info")],
        )

    @classmethod
    def execute(
        cls, pipe=None, image=None, pixel_size=4, colors=16, output_scale=1, grid_mode="Manual", reduce_colors=False, offset_x=0, offset_y=0
    ):
        for name, value, low, high in (
            ("pixel_size", pixel_size, 1, 64),
            ("output_scale", output_scale, 1, 16),
            ("offset_x", offset_x, -63, 63),
            ("offset_y", offset_y, -63, 63),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f"{name} must be an integer between {low} and {high}.")
        if isinstance(colors, bool) or not isinstance(colors, int) or not 1 <= colors <= 256:
            raise ValueError("Colors must be an integer between 1 and 256.")
        source, reference, batch = _input(pipe, image)
        note = "Manual grid"
        if grid_mode == "Auto":
            pixel_size, detected_x, detected_y, note = detect_grid(batch[0])
            offset_x += detected_x
            offset_y += detected_y
        elif grid_mode != "Manual":
            raise ValueError("Unknown grid mode.")
        small = [sample_grid(sample, pixel_size, offset_x, offset_y) for sample in batch]
        if reduce_colors:
            palette = extract_palette(small, colors)
            small = [apply_palette(sample, palette) for sample in small]
        result = [sample_grid(sample, 1, upscale=output_scale) for sample in small]
        updated, output = _output(source, reference, result)
        if reference.shape[-1] == 4:
            alpha = reference[..., 3:4].detach().cpu().to(torch.float64).numpy()
            sampled = np.stack([sample_grid(sample, pixel_size, offset_x, offset_y, output_scale) for sample in alpha])
            output[..., 3:4] = torch.from_numpy(sampled).to(device=reference.device, dtype=reference.dtype)
        return IO.NodeOutput(
            updated, output, f"{note}; pixel size {pixel_size}, offset {offset_x},{offset_y}; output {output.shape[2]}x{output.shape[1]}."
        )


class BubbaPaletteExtract(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="BubbaPaletteExtract",
            display_name="Bubba Palette Extract",
            category="Bubba Nodes/Image/Pixel Art",
            description="Extracts a shared palette from a batch, excluding fully transparent pixels. The pipe retains the source image; the image output is a swatch preview.",
            inputs=[*_image_inputs(), IO.Int.Input("colors", default=16, min=1, max=256)],
            outputs=[
                IO.Custom("BUBBA_PIPE").Output("pipe"),
                IO.Image.Output("swatches"),
                IO.Custom("BUBBA_PALETTE").Output("palette"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, pipe=None, image=None, colors=16):
        source, reference, batch = _input(pipe, image)
        palette = extract_palette(batch, colors)
        cols = min(16, len(palette))
        rows = (len(palette) + cols - 1) // cols
        swatches = np.zeros((rows * 24, cols * 24, 4), dtype=np.uint8)
        for index, color in enumerate(palette):
            y, x = divmod(index, cols)
            swatches[y * 24 : (y + 1) * 24, x * 24 : (x + 1) * 24, :3] = color
            swatches[y * 24 : (y + 1) * 24, x * 24 : (x + 1) * 24, 3] = 255
        preview = torch.from_numpy(swatches[None].astype(np.float32) / 255)
        return IO.NodeOutput(
            source.updated(image=reference), preview, palette.tolist(), f"Extracted {len(palette)} colors from {len(batch)} image(s)."
        )


class BubbaPaletteApply(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="BubbaPaletteApply",
            display_name="Bubba Palette Apply",
            category="Bubba Nodes/Image/Pixel Art",
            description="Maps an image batch to a palette, preserving alpha. Strength 1 keeps output RGB within the palette.",
            inputs=[
                *_image_inputs(),
                IO.Custom("BUBBA_PALETTE").Input("palette"),
                IO.Float.Input("strength", default=1.0, min=0.0, max=1.0, step=0.05),
                IO.Combo.Input("dither", options=["None", "Floyd-Steinberg", "Bayer 4x4"], default="None"),
            ],
            outputs=[*_outputs(), IO.String.Output("info")],
        )

    @classmethod
    def execute(cls, palette, pipe=None, image=None, strength=1.0, dither="None"):
        source, reference, batch = _input(pipe, image)
        palette = validate_palette(palette)
        if not 0 <= strength <= 1 or dither not in {"None", "Floyd-Steinberg", "Bayer 4x4"}:
            raise ValueError("Choose a supported dithering method and a finite strength in [0, 1].")
        if strength == 0:
            return IO.NodeOutput(source.updated(image=reference), reference, "Strength 0; image unchanged.")
        result = [apply_palette(sample, palette, dither, strength) for sample in batch]
        updated, output = _output(source, reference, result)
        # Preserve the original floating-point alpha, including fractional opacity.
        if reference.shape[-1] == 4:
            output[..., 3] = reference[..., 3]
        return IO.NodeOutput(updated, output, f"Applied {len(palette)} colors; {dither}; strength {strength:g}.")


class BubbaDitherPattern(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="BubbaDitherPattern",
            display_name="Bubba Dither Pattern",
            category="Bubba Nodes/Image/Pixel Art",
            description="Palette-aware dithering with an extracted or supplied palette. Pattern texture and uniform levels are optional modes. Pattern controls apply to Ordered, Pattern texture, and Uniform levels. Zero amount bypasses processing; alpha is preserved.",
            inputs=[
                *_image_inputs(),
                IO.Mask.Input("custom_pattern", optional=True),
                IO.Custom("BUBBA_PALETTE").Input("palette", optional=True),
                IO.Int.Input("pattern_scale", default=1, min=1, max=16),
                IO.Float.Input("amount", default=1.0, min=0.0, max=1.0, step=0.01),
                IO.Combo.Input("pattern", options=["Bayer", "Halftone", "Checkerboard", "Custom"], default="Bayer"),
                IO.Combo.Input("pattern_size", options=["2", "4", "8", "16"], default="8"),
                IO.Int.Input("levels", default=2, min=2, max=256),
                IO.Combo.Input("mode", options=["Palette dithering", "Pattern texture", "Uniform levels"], default="Palette dithering"),
                IO.Combo.Input("method", options=["Floyd-Steinberg", "Ordered"], default="Floyd-Steinberg"),
                IO.Int.Input("colors", default=16, min=2, max=256),
                IO.Boolean.Input("grayscale", default=False),
            ],
            outputs=[*_outputs(), IO.String.Output("info")],
        )

    @classmethod
    def execute(
        cls,
        pipe=None,
        image=None,
        custom_pattern=None,
        pattern_scale=1,
        amount=1.0,
        pattern="Bayer",
        pattern_size="8",
        levels=2,
        grayscale=False,
        mode="Palette dithering",
        method="Floyd-Steinberg",
        colors=16,
        palette=None,
    ):
        source, reference, _ = _input(pipe, image, quantize=False)
        if not 0 <= amount <= 1:
            raise ValueError("Amount must be between 0 and 1.")
        if isinstance(levels, bool) or not isinstance(levels, int) or not 2 <= levels <= 256:
            raise ValueError("Levels must be an integer between 2 and 256.")
        if isinstance(pattern_scale, bool) or not isinstance(pattern_scale, int) or not 1 <= pattern_scale <= 16:
            raise ValueError("Pattern scale must be an integer between 1 and 16.")
        if isinstance(colors, bool) or not isinstance(colors, int) or not 2 <= colors <= 256:
            raise ValueError("Colors must be an integer between 2 and 256.")
        if mode not in {"Palette dithering", "Pattern texture", "Uniform levels"}:
            raise ValueError("Unknown dithering mode.")
        if method not in {"Floyd-Steinberg", "Ordered"}:
            raise ValueError("Unknown palette dithering method.")
        if amount == 0:
            return IO.NodeOutput(source.updated(image=reference), reference, "Amount 0; image unchanged.")
        custom = None
        uses_pattern = mode != "Palette dithering" or method == "Ordered"
        if pattern == "Custom" and uses_pattern:
            if custom_pattern is None:
                raise ValueError("Connect a custom_pattern MASK when using Custom.")
            if not isinstance(custom_pattern, torch.Tensor) or not custom_pattern.is_floating_point():
                raise ValueError("Custom pattern must be a floating-point MASK tensor.")
            custom = custom_pattern.detach().cpu().float().numpy()
            if not custom.size or not np.isfinite(custom).all() or (custom < 0).any() or (custom > 1).any():
                raise ValueError("Custom pattern must contain finite values in [0, 1].")
            if custom.ndim == 2:
                custom = custom[None]
            if custom.ndim != 3 or len(custom) not in (1, len(reference)):
                raise ValueError("Custom pattern batch must contain one mask or match the image batch.")
        batch = reference.detach().cpu().float().numpy().copy()
        if grayscale:
            gray = (batch[..., :3] * np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)).sum(axis=-1, keepdims=True)
            batch[..., :3] = gray
        if mode == "Palette dithering":
            quantized_input = np.rint(batch.clip(0, 1) * 255).astype(np.uint8)
            if reference.shape[-1] == 4:
                quantized_input[..., 3] = np.where(batch[..., 3] > 0, np.maximum(quantized_input[..., 3], 1), 0)
            palette = validate_palette(palette) if palette is not None else extract_palette(quantized_input, colors)
            if grayscale:
                gray_palette = np.rint(palette @ np.array([0.2126, 0.7152, 0.0722])).astype(np.uint8)
                palette = np.repeat(gray_palette[:, None], 3, axis=1)
            # Adapt ordered noise to the palette's typical nearest-color spacing.
            distances = np.sqrt(((palette[:, None].astype(float) - palette[None].astype(float)) ** 2).mean(axis=2))
            np.fill_diagonal(distances, np.inf)
            spread = float(np.median(distances.min(axis=1))) if len(palette) > 1 else 0.0
        h, w = batch.shape[1:3]
        for index in range(len(batch)):
            if mode == "Palette dithering" and method == "Floyd-Steinberg":
                original = quantized_input[index]
                nearest = apply_palette(original, palette)
                prepared = np.rint(nearest * (1 - amount) + original * amount).astype(np.uint8)
                batch[index, ..., :3] = apply_palette(prepared, palette, "Floyd-Steinberg")[..., :3] / 255.0
                continue
            mask = custom[index if len(custom) > 1 else 0] if custom is not None else None
            tile = dither_pattern(pattern, int(pattern_size), pattern_scale, mask)
            tiled = tile[np.arange(h)[:, None] % tile.shape[0], np.arange(w)[None, :] % tile.shape[1]]
            rgb = batch[index, ..., :3].clip(0, 1)
            if mode == "Pattern texture":
                batch[index, ..., :3] = (rgb + amount * tiled[..., None]).clip(0, 1)
                continue
            if mode == "Palette dithering":
                prepared = quantized_input[index].copy()
                prepared[..., :3] = np.rint(rgb * 255 + amount * spread * tiled[..., None]).clip(0, 255).astype(np.uint8)
                batch[index, ..., :3] = apply_palette(prepared, palette)[..., :3] / 255.0
                continue
            scaled = rgb * (levels - 1)
            lower = np.floor(scaled)
            fraction = scaled - lower
            threshold = 0.5 + amount * tiled[..., None]
            # Choose neighboring discrete levels; never blend the pattern into RGB.
            upper = (fraction > threshold) & (fraction > 0)
            batch[index, ..., :3] = (lower + upper).clip(0, levels - 1) / (levels - 1)
        output = torch.from_numpy(batch).to(device=reference.device, dtype=reference.dtype)
        if reference.shape[-1] == 4:
            output[..., 3] = reference[..., 3]
        updated = source.updated(image=output, latent=None)
        detail = f"{method}, {len(palette)} colors" if mode == "Palette dithering" else pattern
        return IO.NodeOutput(updated, output, f"{mode}: {detail}; amount {amount:g}.")
