from __future__ import annotations

import uuid

import numpy as np
import torch
from comfy_api.latest import IO
from PIL import Image, ImageDraw

from ..compat.core_nodes import LoraApplier, common_ksampler
from ..compat.paths import get_filename_list
from ..compat.sampling import sampler_names, scheduler_names
from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.image_ops import decode_latent, tensor_sample_to_pil
from ..utils.prompting import encode_conditioning
from .model_compare_sheet import _BACKGROUNDS, _background_rgb, _font

_AXES = ["seed", "steps", "cfg", "denoise", "sampler_name", "scheduler", "lora_strength", "positive_suffix"]
_MAX_CELLS = 64


def _parse_values(axis: str, text: str) -> list:
    values = []
    separator = "|" if axis == "positive_suffix" else ","
    for item in text.replace("\n", separator).split(separator):
        item = item.strip()
        if not item:
            continue
        if axis in ("seed", "steps"):
            values.append(int(item))
        elif axis in ("cfg", "denoise", "lora_strength"):
            values.append(float(item))
        elif axis == "positive_suffix":
            values.append(item)
        else:
            options = sampler_names() if axis == "sampler_name" else scheduler_names()
            if item not in options:
                raise ValueError(f"Unknown {axis} '{item}' in XY sweep.")
            values.append(item)
    return values


def _axis_labels(axis: str, values: list) -> list[str]:
    return [f"{axis}={value:g}" if isinstance(value, float) else f"{axis}={value}" for value in values]


def _text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return right - left, bottom - top


class BubbaXYSweep(IO.ComfyNode):
    """Sample a grid of seed/steps/CFG/sampler/scheduler/denoise combinations into one labeled sheet."""

    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaXYSweep",
            display_name="Bubba XY Sweep",
            category="Bubba Nodes/Generation",
            description=(
                "Samples every X/Y value combination and composes a labeled grid. Values are comma-separated; positive_suffix values are separated by |. "
                "lora_strength applies sweep_lora at each strength, and lora_strength or positive_suffix re-encode the pipe prompts with the pipe CLIP."
            ),
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Latent.Input("latent", optional=True),
                IO.Model.Input("model", optional=True),
                IO.Vae.Input("vae", optional=True),
                IO.Conditioning.Input("positive", optional=True),
                IO.Conditioning.Input("negative", optional=True),
                IO.Int.Input("seed", default=0, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True),
                IO.Int.Input("steps", default=20, min=1, max=10000),
                IO.Float.Input("cfg", default=8.0, min=0.0, max=100.0, step=0.1, round=0.01),
                IO.Combo.Input("sampler_name", options=sampler_names()),
                IO.Combo.Input("scheduler", options=scheduler_names()),
                IO.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.01),
                IO.Combo.Input(
                    "sweep_lora", options=["", *get_filename_list("loras")], default="", tooltip="LoRA used by the lora_strength axis."
                ),
                IO.Combo.Input("x_axis", options=_AXES, default="cfg"),
                IO.String.Input("x_values", default="4, 6, 8"),
                IO.Combo.Input("y_axis", options=["none", *_AXES], default="steps"),
                IO.String.Input("y_values", default="15, 20, 30"),
                IO.Int.Input("gap", default=8, min=0, max=256),
                IO.Int.Input("font_size", default=28, min=8, max=256),
                IO.Combo.Input("background", options=_BACKGROUNDS, default="Black"),
            ],
            outputs=[
                pipe.Output("pipe"),
                IO.Image.Output("image"),
                IO.Image.Output("cells"),
                metadata.Output("metadata"),
                IO.String.Output("info"),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(
        cls,
        seed,
        steps,
        cfg,
        sampler_name,
        scheduler,
        denoise,
        x_axis,
        x_values,
        y_axis,
        y_values,
        gap,
        font_size,
        background,
        pipe=None,
        latent=None,
        model=None,
        vae=None,
        positive=None,
        negative=None,
        sweep_lora="",
    ):
        if x_axis == y_axis:
            raise ValueError("XY sweep needs different X and Y axes.")
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_model = resolve_pipe_value(model, source_pipe.model, "model")
        resolved_latent = resolve_pipe_value(latent, source_pipe.latent, "latent")
        resolved_positive = resolve_pipe_value(positive, source_pipe.positive, "positive conditioning")
        resolved_negative = resolve_pipe_value(negative, source_pipe.negative, "negative conditioning")
        resolved_vae = resolve_pipe_value(vae, source_pipe.vae, "vae")

        base = {"seed": seed, "steps": steps, "cfg": cfg, "denoise": denoise, "sampler_name": sampler_name, "scheduler": scheduler}
        base.update(lora_strength=None, positive_suffix=None)
        x_list = _parse_values(x_axis, x_values) or [base[x_axis]]
        has_y = y_axis != "none"
        y_list = (_parse_values(y_axis, y_values) or [base[y_axis]]) if has_y else [None]
        if len(x_list) * len(y_list) > _MAX_CELLS:
            raise ValueError(f"XY sweep is limited to {_MAX_CELLS} images.")

        cells = []
        for y_value in y_list:
            for x_value in x_list:
                settings = {**base, x_axis: x_value}
                if has_y:
                    settings[y_axis] = y_value
                cell_model, cell_positive, cell_negative = cls._cell_inputs(
                    settings, source_pipe, resolved_model, resolved_positive, resolved_negative, sweep_lora
                )
                sampled = common_ksampler(
                    cell_model,
                    settings["seed"],
                    settings["steps"],
                    settings["cfg"],
                    settings["sampler_name"],
                    settings["scheduler"],
                    cell_positive,
                    cell_negative,
                    resolved_latent,
                    denoise=settings["denoise"],
                )[0]
                cells.append(decode_latent(resolved_vae, sampled)[0])

        x_labels = _axis_labels(x_axis, x_list)
        y_labels = _axis_labels(y_axis, y_list) if has_y else []
        sheet = cls._compose(cells, x_labels, y_labels, int(gap), int(font_size), _background_rgb(background))
        reference = cells[0]
        grid = torch.from_numpy(np.asarray(sheet, dtype=np.float32) / 255.0).to(device=reference.device, dtype=reference.dtype).unsqueeze(0)
        summary = "XY sweep " + " | ".join(", ".join(labels) for labels in (x_labels, y_labels) if labels)
        # sweep_index -1 marks the sheet; BubbaSaveImage numbers the cells when it saves the cells batch.
        metadata = source_pipe.metadata.updated(
            seed=seed,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            denoise=denoise,
            notes=summary,
            sweep_id=uuid.uuid4().hex[:16],
            sweep_x_labels=x_labels,
            sweep_y_labels=y_labels,
            sweep_index=-1,
        )
        result_pipe = source_pipe.updated(
            model=resolved_model,
            vae=resolved_vae,
            positive=resolved_positive,
            negative=resolved_negative,
            image=grid,
            latent=None,
            mask=None,
            metadata=metadata,
        )
        return IO.NodeOutput(result_pipe, grid, torch.stack(cells), metadata, summary)

    @staticmethod
    def _cell_inputs(settings, source_pipe, model, positive, negative, sweep_lora):
        strength, suffix = settings["lora_strength"], settings["positive_suffix"]
        if strength is None and suffix is None:
            return model, positive, negative
        clip = resolve_pipe_value(None, source_pipe.clip, "clip")
        if strength is not None:
            if not sweep_lora:
                raise ValueError("Choose sweep_lora to sweep lora_strength.")
            model, clip = LoraApplier().apply(model, clip, sweep_lora, strength, strength)
        positive_text = (
            f"{source_pipe.positive_prompt}, {suffix}" if suffix and source_pipe.positive_prompt else suffix or source_pipe.positive_prompt
        )
        return model, encode_conditioning(clip, positive_text), encode_conditioning(clip, source_pipe.negative_prompt)

    @staticmethod
    def _compose(cells, x_labels, y_labels, gap, font_size, background_rgb) -> Image.Image:
        pil_cells = [tensor_sample_to_pil(cell).convert("RGB") for cell in cells]
        cell_w, cell_h = pil_cells[0].size
        font = _font(font_size)
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        pad = max(4, font_size // 3)
        header_h = max(_text_size(probe, label, font)[1] for label in x_labels) + pad * 2
        label_w = max(_text_size(probe, label, font)[0] for label in y_labels) + pad * 2 if y_labels else 0

        columns, rows = len(x_labels), max(1, len(y_labels))
        sheet = Image.new(
            "RGB",
            (label_w + columns * cell_w + (columns - 1) * gap, header_h + rows * cell_h + (rows - 1) * gap),
            background_rgb,
        )
        draw = ImageDraw.Draw(sheet)
        text_fill = (0, 0, 0) if sum(background_rgb) > 384 else (255, 255, 255)
        for column, label in enumerate(x_labels):
            text_w, _ = _text_size(probe, label, font)
            draw.text((label_w + column * (cell_w + gap) + max(0, (cell_w - text_w) // 2), pad), label, font=font, fill=text_fill)
        for row, label in enumerate(y_labels):
            _, text_h = _text_size(probe, label, font)
            draw.text((pad, header_h + row * (cell_h + gap) + max(0, (cell_h - text_h) // 2)), label, font=font, fill=text_fill)
        for index, cell in enumerate(pil_cells):
            row, column = divmod(index, columns)
            sheet.paste(cell, (label_w + column * (cell_w + gap), header_h + row * (cell_h + gap)))
        return sheet
