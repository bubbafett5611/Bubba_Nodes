from __future__ import annotations

import torch
import torch.nn.functional as F
from comfy_api.latest import IO

from ..compat.sampling import common_upscale
from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value

_RESIZE_MODES = ["scale_by", "stretch", "crop", "pad"]
_RESIZE_METHODS = ["lanczos", "bicubic", "bilinear", "area", "nearest-exact"]
_MASK_MODES = ["grow", "shrink", "blur", "invert", "threshold"]


def _resize(pixels: torch.Tensor, width: int, height: int, method: str, crop: str) -> torch.Tensor:
    return common_upscale(pixels.movedim(-1, 1), width, height, method, crop).movedim(1, -1)


def _pad_to(pixels: torch.Tensor, width: int, height: int) -> torch.Tensor:
    left, top = (width - pixels.shape[2]) // 2, (height - pixels.shape[1]) // 2
    return F.pad(pixels, (0, 0, left, width - pixels.shape[2] - left, top, height - pixels.shape[1] - top))


def _transform(pixels: torch.Tensor, mode: str, width: int, height: int, scale: float, method: str) -> torch.Tensor:
    if mode == "scale_by":
        return _resize(pixels, max(1, round(pixels.shape[2] * scale)), max(1, round(pixels.shape[1] * scale)), method, "disabled")
    if mode == "stretch":
        return _resize(pixels, width, height, method, "disabled")
    if mode == "crop":
        return _resize(pixels, width, height, method, "center")
    fit = min(width / pixels.shape[2], height / pixels.shape[1])
    scaled = _resize(pixels, max(1, round(pixels.shape[2] * fit)), max(1, round(pixels.shape[1] * fit)), method, "disabled")
    return _pad_to(scaled, width, height)


class BubbaImageResize(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaImageResize",
            display_name="Bubba Image Resize",
            category="Bubba Nodes/Image",
            description="Scales, stretches, center-crops, or pads the image to a size. The mask follows the image; a stale latent is dropped.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                IO.Mask.Input("mask", optional=True),
                IO.Int.Input("width", default=1024, min=1, max=16384),
                IO.Int.Input("height", default=1024, min=1, max=16384),
                IO.Float.Input("scale", default=1.0, min=0.01, max=16.0, step=0.01, tooltip="Used by scale_by."),
                IO.Combo.Input("method", options=_RESIZE_METHODS),
                IO.Combo.Input("mode", options=_RESIZE_MODES),
            ],
            outputs=[pipe.Output("pipe"), IO.Image.Output("image"), IO.Mask.Output("mask")],
        )

    @classmethod
    def execute(cls, width, height, scale, method, mode, pipe=None, image=None, mask=None):
        source_pipe = BubbaPipe.coerce(pipe)
        source_image = resolve_pipe_value(image, source_pipe.image, "image")
        source_mask = mask if mask is not None else source_pipe.mask
        resized = _transform(source_image, mode, width, height, scale, method)
        resized_mask = None
        if source_mask is not None and tuple(source_mask.shape[-2:]) == tuple(source_image.shape[1:3]):
            resized_mask = _transform(source_mask.reshape(-1, *source_mask.shape[-2:], 1), mode, width, height, scale, "nearest-exact")[
                ..., 0
            ]
        return IO.NodeOutput(source_pipe.updated(image=resized, mask=resized_mask, latent=None), resized, resized_mask)


def _gaussian_blur(mask: torch.Tensor, radius: int) -> torch.Tensor:
    sigma = max(radius / 2, 0.5)
    offsets = torch.arange(-radius, radius + 1, dtype=mask.dtype, device=mask.device)
    kernel = torch.exp(-(offsets**2) / (2 * sigma**2))
    kernel = kernel / kernel.sum()
    padded = F.pad(mask, (radius, radius, radius, radius), mode="replicate")
    padded = F.conv2d(padded, kernel.view(1, 1, 1, -1))
    return F.conv2d(padded, kernel.view(1, 1, -1, 1))


class BubbaMaskOps(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaMaskOps",
            display_name="Bubba Mask Ops",
            category="Bubba Nodes/Image",
            description="Grows, shrinks, blurs, inverts, or thresholds the mask. Amount is in pixels.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Mask.Input("mask", optional=True),
                IO.Int.Input("amount", default=8, min=0, max=512),
                IO.Combo.Input("mode", options=_MASK_MODES),
            ],
            outputs=[pipe.Output("pipe"), IO.Mask.Output("mask")],
        )

    @classmethod
    def execute(cls, amount, mode, pipe=None, mask=None):
        source_pipe = BubbaPipe.coerce(pipe)
        source = resolve_pipe_value(mask, source_pipe.mask, "mask")
        batch = source.reshape(-1, 1, source.shape[-2], source.shape[-1])
        if mode == "invert":
            result = 1.0 - batch
        elif mode == "threshold":
            result = (batch > 0.5).to(batch.dtype)
        elif amount == 0:
            result = batch
        elif mode == "grow":
            result = F.max_pool2d(batch, 2 * amount + 1, stride=1, padding=amount)
        elif mode == "shrink":
            result = -F.max_pool2d(-batch, 2 * amount + 1, stride=1, padding=amount)
        else:
            result = _gaussian_blur(batch, amount)
        result = result[:, 0]
        return IO.NodeOutput(source_pipe.updated(mask=result), result)


class BubbaImageBatchSelect(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaImageBatchSelect",
            display_name="Bubba Image Batch Select",
            category="Bubba Nodes/Image",
            description="Picks `count` images starting at `index` (negative counts from the end). A matching mask batch is sliced too.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                IO.Mask.Input("mask", optional=True),
                IO.Int.Input("index", default=0, min=-4096, max=4096),
                IO.Int.Input("count", default=1, min=1, max=4096),
            ],
            outputs=[pipe.Output("pipe"), IO.Image.Output("image"), IO.Mask.Output("mask")],
        )

    @classmethod
    def execute(cls, index, count, pipe=None, image=None, mask=None):
        source_pipe = BubbaPipe.coerce(pipe)
        source_image = resolve_pipe_value(image, source_pipe.image, "image")
        source_mask = mask if mask is not None else source_pipe.mask
        total = source_image.shape[0]
        start = min(index if index >= 0 else max(total + index, 0), total - 1)
        stop = min(start + count, total)
        picked = source_image[start:stop]
        picked_mask = source_mask[start:stop] if source_mask is not None and source_mask.shape[0] == total else None
        return IO.NodeOutput(source_pipe.updated(image=picked, mask=picked_mask, latent=None), picked, picked_mask)
