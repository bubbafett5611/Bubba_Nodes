from comfy_api.latest import IO

from ..compat.core_nodes import LoraApplier
from ..compat.paths import get_filename_list
from ..models import BubbaMetadata, BubbaPipe
from ..utils.checkpointing import checkpoint_display_name


class BubbaLoraLoader(IO.ComfyNode):
    """Loads a LoRA and applies it to MODEL and CLIP, recording the LoRA name in metadata.
    Multiple BubbaLoraLoader nodes can be chained; each appends its LoRA to the metadata list."""

    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaLoraLoader",
            display_name="Bubba LoRA Loader",
            category="Bubba Nodes/Generation",
            description="Applies a LoRA to MODEL and CLIP and records it in metadata.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Model.Input("model", optional=True),
                IO.Clip.Input("clip", optional=True),
                IO.Combo.Input("lora_name", options=get_filename_list("loras")),
                IO.Float.Input("strength_model", default=1.0, min=-100.0, max=100.0, step=0.01),
                IO.Float.Input("strength_clip", default=1.0, min=-100.0, max=100.0, step=0.01),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Model.Output("model"),
                IO.Clip.Output("clip"),
                IO.String.Output("lora_name"),
            ],
        )

    @classmethod
    def execute(cls, lora_name, strength_model, strength_clip, pipe=None, metadata=None, model=None, clip=None):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_model = model if model is not None else source_pipe.model
        resolved_clip = clip if clip is not None else source_pipe.clip
        if resolved_model is None and resolved_clip is None:
            raise ValueError("LoRA loading requires MODEL, CLIP, or a pipe containing either.")
        strength_model = strength_model if resolved_model is not None else 0
        strength_clip = strength_clip if resolved_clip is not None else 0
        model_out, clip_out = LoraApplier().apply(resolved_model, resolved_clip, lora_name, strength_model, strength_clip)

        display_name = checkpoint_display_name(lora_name)
        existing = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        applied = bool(strength_model or strength_clip)
        updated_metadata = existing.updated(
            loras=list(existing.loras) + ([display_name] if applied else []),
            lora_strengths=existing.lora_strengths + ([[strength_model, strength_clip]] if applied else []),
        )
        updated_pipe = source_pipe.updated(
            model=model_out,
            clip=clip_out,
            metadata=updated_metadata,
            positive=None if strength_clip or resolved_clip is not source_pipe.clip else source_pipe.positive,
            negative=None if strength_clip or resolved_clip is not source_pipe.clip else source_pipe.negative,
        )

        return IO.NodeOutput(updated_pipe, updated_metadata, model_out, clip_out, display_name)
