import numpy as np
from PIL import Image, ImageDraw
import torch
from comfy_api.latest import IO

from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value
from .model_compare_sheet import _font
from ..utils.image_ops import pil_to_tensor_like, pipe_with_edited_image, tensor_sample_to_pil


_TEXT_COLORS = {"white": (255, 255, 255), "black": (0, 0, 0), "gray": (128, 128, 128)}
_ANCHOR_POINTS = [
    "top_left",
    "top_center",
    "top_right",
    "center_left",
    "center",
    "center_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
]


def _resolve_anchor_position(anchor: str, base_w: int, base_h: int, mark_w: int, mark_h: int) -> tuple[int, int]:
    if anchor == "top_left":
        return 0, 0
    if anchor == "top_center":
        return (base_w - mark_w) // 2, 0
    if anchor == "top_right":
        return base_w - mark_w, 0
    if anchor == "center_left":
        return 0, (base_h - mark_h) // 2
    if anchor == "center":
        return (base_w - mark_w) // 2, (base_h - mark_h) // 2
    if anchor == "center_right":
        return base_w - mark_w, (base_h - mark_h) // 2
    if anchor == "bottom_left":
        return 0, base_h - mark_h
    if anchor == "bottom_center":
        return (base_w - mark_w) // 2, base_h - mark_h
    if anchor == "bottom_right":
        return base_w - mark_w, base_h - mark_h
    return 0, 0


def _apply_alpha(image: Image.Image, alpha: float) -> Image.Image:
    clamped_alpha = max(0.0, min(1.0, float(alpha)))
    rgba = image.convert("RGBA")
    if clamped_alpha >= 1.0:
        return rgba

    channels = rgba.split()
    alpha_channel = channels[3].point(lambda value: int(value * clamped_alpha))
    rgba.putalpha(alpha_channel)
    return rgba


def _build_watermark_rgba(watermark, watermark_mask=None) -> Image.Image | None:
    if watermark is None or watermark.shape[0] == 0:
        return None

    mark_pil = tensor_sample_to_pil(watermark[0])
    if mark_pil.mode != "RGBA":
        mark_pil = mark_pil.convert("RGBA")

    if watermark_mask is not None and watermark_mask.shape[0] > 0:
        if not torch.isfinite(watermark_mask).all() or torch.any(watermark_mask < 0) or torch.any(watermark_mask > 1):
            raise ValueError("Watermark mask must contain finite values in [0, 1].")
        mask_sample = np.clip(255.0 * watermark_mask[0].cpu().numpy(), 0, 255).astype(np.uint8)
        if mask_sample.ndim == 3:
            mask_sample = mask_sample[..., 0]
        # ComfyUI mask convention is inverted relative to image alpha: 1.0 means masked/transparent.
        mask_sample = 255 - mask_sample
        mask_pil = Image.fromarray(mask_sample).convert("L")
        if mask_pil.size != mark_pil.size:
            mask_pil = mask_pil.resize(mark_pil.size, Image.Resampling.LANCZOS)
        mark_pil.putalpha(mask_pil)

    return mark_pil


def _overlay_watermark(base: Image.Image, mark: Image.Image, pos_x: int, pos_y: int) -> Image.Image:
    return _overlay_marks(base, mark, [(pos_x, pos_y)])


def _overlay_marks(base: Image.Image, mark: Image.Image, positions: list[tuple[int, int]]) -> Image.Image:
    base_rgba = base.convert("RGBA")
    canvas = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    for position in positions:
        canvas.paste(mark, position, mark)
    return Image.alpha_composite(base_rgba, canvas)


def _build_text_rgba(text: str, size: int, color: str) -> Image.Image:
    font = _font(size)
    left, top, right, bottom = ImageDraw.Draw(Image.new("L", (1, 1))).multiline_textbbox((0, 0), text, font=font)
    mark = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
    ImageDraw.Draw(mark).multiline_text((-left, -top), text, font=font, fill=_TEXT_COLORS[color] + (255,))
    return mark


def _tile_positions(
    base_w: int, base_h: int, mark_w: int, mark_h: int, spacing: int, x_offset: int, y_offset: int
) -> list[tuple[int, int]]:
    step_x, step_y = mark_w + spacing, mark_h + spacing
    start_x, start_y = x_offset % step_x - step_x, y_offset % step_y - step_y
    return [(x, y) for y in range(start_y, base_h, step_y) for x in range(start_x, base_w, step_x)]


class BubbaWatermark(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaWatermark",
            display_name="Bubba Watermark Overlay",
            category="Bubba Nodes/Image/Overlay",
            description="Adds a positioned, scaled watermark image or text, optionally rotated or tiled across the image.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("watermark", optional=True, tooltip="Watermark image; used instead of text when connected."),
                IO.Image.Input("image", optional=True),
                IO.Mask.Input("watermark_mask", optional=True),
                IO.Float.Input("image_scale", default=1.0, min=0.01, max=10.0, step=0.01),
                IO.Float.Input("alpha", default=1.0, min=0.0, max=1.0, step=0.01),
                IO.Int.Input("x_offset", default=0, min=-8192, max=8192),
                IO.Int.Input("y_offset", default=0, min=-8192, max=8192),
                IO.Int.Input("text_size", default=48, min=8, max=1024),
                IO.Int.Input("tile_spacing", default=64, min=0, max=4096),
                IO.Float.Input("rotation", default=0.0, min=-180.0, max=180.0, step=1.0),
                IO.Combo.Input("text_color", options=list(_TEXT_COLORS), default="white"),
                IO.Boolean.Input("tile", default=False, tooltip="Repeat the watermark across the whole image."),
                IO.Boolean.Input("enabled", default=True),
                IO.Combo.Input("anchor", options=_ANCHOR_POINTS, default="bottom_right"),
                IO.String.Input("text", default="", multiline=True),
            ],
            outputs=[pipe.Output("pipe"), IO.Image.Output("image")],
        )

    @staticmethod
    def _resolve_anchor_position(anchor: str, base_w: int, base_h: int, mark_w: int, mark_h: int) -> tuple[int, int]:
        return _resolve_anchor_position(anchor, base_w, base_h, mark_w, mark_h)

    @classmethod
    def execute(
        cls,
        enabled,
        anchor,
        image_scale,
        alpha,
        x_offset,
        y_offset,
        text="",
        text_size=48,
        tile_spacing=64,
        rotation=0.0,
        text_color="white",
        tile=False,
        pipe=None,
        image=None,
        watermark=None,
        watermark_mask=None,
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_image = resolve_pipe_value(image, source_pipe.image, "image")
        if not enabled:
            return IO.NodeOutput(pipe_with_edited_image(source_pipe, resolved_image, resolved_image), resolved_image)

        mark_pil = _build_watermark_rgba(watermark, watermark_mask=watermark_mask)
        if mark_pil is None and text.strip():
            mark_pil = _build_text_rgba(text.strip(), text_size, text_color)
        if mark_pil is None:
            return IO.NodeOutput(pipe_with_edited_image(source_pipe, resolved_image, resolved_image), resolved_image)

        scale = max(0.01, float(image_scale))
        scaled_w = max(1, int(round(mark_pil.width * scale)))
        scaled_h = max(1, int(round(mark_pil.height * scale)))
        if (scaled_w, scaled_h) != mark_pil.size:
            mark_pil = mark_pil.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
        mark_pil = _apply_alpha(mark_pil, alpha)
        if rotation:
            mark_pil = mark_pil.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)

        output = []
        for sample in resolved_image:
            src_pil = tensor_sample_to_pil(sample)
            base_w, base_h = src_pil.size

            if tile:
                positions = _tile_positions(base_w, base_h, mark_pil.width, mark_pil.height, tile_spacing, x_offset, y_offset)
            else:
                anchor_x, anchor_y = _resolve_anchor_position(anchor, base_w, base_h, mark_pil.width, mark_pil.height)
                positions = [(int(anchor_x + x_offset), int(anchor_y + y_offset))]
            composed = _overlay_marks(src_pil, mark_pil, positions)

            output.append(
                pil_to_tensor_like(
                    composed,
                    sample,
                    device=resolved_image.device,
                    dtype=resolved_image.dtype,
                )
            )

        output_image = torch.stack(output, dim=0)
        return IO.NodeOutput(pipe_with_edited_image(source_pipe, resolved_image, output_image), output_image)
