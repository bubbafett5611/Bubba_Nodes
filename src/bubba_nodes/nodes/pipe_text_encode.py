from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.prompting import apply_clip_skip, encode_conditioning


class BubbaPipeTextEncode(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaPipeTextEncode",
            display_name="Bubba Pipe Text Encode",
            category="Bubba Nodes/Prompt",
            description="Encodes the pipe prompts with the pipe CLIP. Non-empty text overrides the pipe prompt; clip skip 0 keeps the CLIP as is.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Clip.Input("clip", optional=True),
                IO.String.Input("positive_prompt", default="", multiline=True),
                IO.String.Input("negative_prompt", default="", multiline=True),
                IO.Int.Input("clip_skip", default=0, min=0, max=24),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Conditioning.Output("positive"),
                IO.Conditioning.Output("negative"),
            ],
        )

    @classmethod
    def execute(cls, positive_prompt, negative_prompt, clip_skip, pipe=None, metadata=None, clip=None):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_clip = resolve_pipe_value(clip, source_pipe.clip, "clip")
        positive_text = positive_prompt.strip() or source_pipe.positive_prompt
        negative_text = negative_prompt.strip() or source_pipe.negative_prompt
        resolved_clip, applied_skip = apply_clip_skip(resolved_clip, clip_skip)
        positive = encode_conditioning(resolved_clip, positive_text)
        negative = encode_conditioning(resolved_clip, negative_text)
        existing = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        updated_metadata = existing.updated(
            positive_prompt=positive_text,
            negative_prompt=negative_text,
            clip_skip=applied_skip or existing.clip_skip,
        )
        updated_pipe = source_pipe.updated(
            clip=resolved_clip,
            positive=positive,
            negative=negative,
            positive_prompt=positive_text,
            negative_prompt=negative_text,
            metadata=updated_metadata,
        )
        return IO.NodeOutput(updated_pipe, updated_metadata, positive, negative)
