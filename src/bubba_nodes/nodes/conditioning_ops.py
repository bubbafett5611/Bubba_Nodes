from __future__ import annotations

import torch
from comfy_api.latest import IO

from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value

_TARGETS = ["positive", "negative"]
_MODES = ["combine", "concat", "zero_out", "set_area"]


def combine(base, extra):
    return base + extra


def concat(base, extra):
    source = extra[0][0]
    return [[torch.cat((entry[0], source), dim=1), entry[1].copy()] for entry in base]


def zero_out(base):
    zeroed = []
    for tensor, options in base:
        options = options.copy()
        if isinstance(options.get("pooled_output"), torch.Tensor):
            options["pooled_output"] = torch.zeros_like(options["pooled_output"])
        zeroed.append([torch.zeros_like(tensor), options])
    return zeroed


def set_area(base, width, height, x, y, strength):
    area = (height // 8, width // 8, y // 8, x // 8)
    return [[tensor, {**options, "area": area, "strength": strength, "set_area_to_bounds": False}] for tensor, options in base]


class BubbaConditioningOps(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaConditioningOps",
            display_name="Bubba Conditioning Ops",
            category="Bubba Nodes/Generation",
            description="Combine, concat, zero out, or set the area of the positive or negative conditioning.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Conditioning.Input("positive", optional=True),
                IO.Conditioning.Input("negative", optional=True),
                IO.Conditioning.Input("extra", optional=True, tooltip="Second conditioning for combine and concat."),
                IO.Int.Input("width", default=512, min=64, max=16384, step=8),
                IO.Int.Input("height", default=512, min=64, max=16384, step=8),
                IO.Int.Input("x", default=0, min=0, max=16384, step=8),
                IO.Int.Input("y", default=0, min=0, max=16384, step=8),
                IO.Float.Input("strength", default=1.0, min=0.0, max=10.0, step=0.01),
                IO.Combo.Input("target", options=_TARGETS),
                IO.Combo.Input("mode", options=_MODES),
            ],
            outputs=[pipe.Output("pipe"), IO.Conditioning.Output("positive"), IO.Conditioning.Output("negative")],
        )

    @classmethod
    def execute(cls, width, height, x, y, strength, target, mode, pipe=None, positive=None, negative=None, extra=None):
        source_pipe = BubbaPipe.coerce(pipe)
        conditioning = {
            "positive": positive if positive is not None else source_pipe.positive,
            "negative": negative if negative is not None else source_pipe.negative,
        }
        base = resolve_pipe_value(conditioning[target], None, f"{target} conditioning")
        if mode in ("combine", "concat"):
            second = resolve_pipe_value(extra, None, "extra conditioning")
            conditioning[target] = (combine if mode == "combine" else concat)(base, second)
        elif mode == "zero_out":
            conditioning[target] = zero_out(base)
        else:
            conditioning[target] = set_area(base, width, height, x, y, strength)
        updated_pipe = source_pipe.updated(positive=conditioning["positive"], negative=conditioning["negative"])
        return IO.NodeOutput(updated_pipe, conditioning["positive"], conditioning["negative"])
