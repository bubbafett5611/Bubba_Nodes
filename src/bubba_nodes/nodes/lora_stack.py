from comfy_api.latest import IO

from ..compat.core_nodes import LoraApplier
from ..compat.paths import get_filename_list
from ..models import BubbaMetadata, BubbaPipe
from ..utils.checkpointing import checkpoint_display_name


_NONE_LORA = "None"
_LORA_SLOT_COUNT = 6


def _lora_choices() -> list[str]:
    choices = [_NONE_LORA]
    choices.extend(name for name in get_filename_list("loras") if name != _NONE_LORA)
    return choices


class BubbaLoraStack(IO.ComfyNode):
    """Applies several LoRAs in order while recording each applied LoRA in metadata."""

    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        inputs = [
            pipe.Input("pipe", optional=True),
            metadata.Input("metadata", optional=True),
            IO.Model.Input("model", optional=True),
            IO.Clip.Input("clip", optional=True),
        ]
        for index in range(1, _LORA_SLOT_COUNT + 1):
            inputs.append(IO.Combo.Input(f"lora_{index}_name", options=_lora_choices()))
        for index in range(1, _LORA_SLOT_COUNT + 1):
            inputs.extend(
                [
                    IO.Float.Input(f"lora_{index}_strength_model", default=1.0, min=-100.0, max=100.0, step=0.01),
                    IO.Float.Input(f"lora_{index}_strength_clip", default=1.0, min=-100.0, max=100.0, step=0.01),
                ]
            )
        for index in range(1, _LORA_SLOT_COUNT + 1):
            inputs.append(IO.Boolean.Input(f"lora_{index}_enabled", default=index == 1))
        return IO.Schema(
            node_id="BubbaLoraStack",
            display_name="Bubba LoRA Stack",
            category="Bubba Nodes/Generation",
            description="Applies up to six LoRAs in slot order and records them in metadata.",
            inputs=inputs,
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Model.Output("model"),
                IO.Clip.Output("clip"),
                IO.String.Output("lora_names"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, pipe=None, metadata=None, model=None, clip=None, **kwargs):
        source_pipe = BubbaPipe.coerce(pipe)
        current_model = model if model is not None else source_pipe.model
        current_clip = clip if clip is not None else source_pipe.clip
        if current_model is None and current_clip is None:
            raise ValueError("LoRA stack requires MODEL, CLIP, or a pipe containing either.")
        existing = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)

        applied_names: list[str] = []
        applied_strengths: list[list[float]] = []
        clip_changed = current_clip is not source_pipe.clip
        for index in range(1, _LORA_SLOT_COUNT + 1):
            enabled = bool(kwargs.get(f"lora_{index}_enabled", index == 1))
            lora_name = kwargs.get(f"lora_{index}_name", _NONE_LORA)
            if not enabled or not lora_name or lora_name == _NONE_LORA:
                continue

            strength_model = float(kwargs.get(f"lora_{index}_strength_model", 1.0))
            strength_clip = float(kwargs.get(f"lora_{index}_strength_clip", 1.0))
            strength_model = strength_model if current_model is not None else 0
            strength_clip = strength_clip if current_clip is not None else 0
            if not strength_model and not strength_clip:
                continue
            clip_changed = clip_changed or bool(strength_clip)
            current_model, current_clip = LoraApplier().apply(current_model, current_clip, lora_name, strength_model, strength_clip)
            applied_names.append(checkpoint_display_name(lora_name))
            applied_strengths.append([strength_model, strength_clip])

        updated_metadata = existing.updated(
            loras=list(existing.loras) + applied_names,
            lora_strengths=existing.lora_strengths + applied_strengths,
        )
        updated_pipe = source_pipe.updated(
            model=current_model,
            clip=current_clip,
            metadata=updated_metadata,
            positive=None if clip_changed else source_pipe.positive,
            negative=None if clip_changed else source_pipe.negative,
        )
        lora_names = ", ".join(applied_names)
        info = f"Applied {len(applied_names)} LoRA(s): {lora_names}" if applied_names else "No LoRAs applied."

        return IO.NodeOutput(updated_pipe, updated_metadata, current_model, current_clip, lora_names, info)
