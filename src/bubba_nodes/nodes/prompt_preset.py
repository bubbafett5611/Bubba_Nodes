from __future__ import annotations

from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..utils.preset_store import read_store, store_stamp, write_store

_MODES = ["load", "save"]
_STORE = "prompt_presets.json"


class BubbaPromptPreset(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaPromptPreset",
            display_name="Bubba Prompt Preset",
            category="Bubba Nodes/Prompt",
            description="Saves or loads a named positive/negative prompt pair in the ComfyUI user folder.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.String.Input("positive_prompt", default="", multiline=True, tooltip="Save mode: empty falls back to the pipe prompt."),
                IO.String.Input("negative_prompt", default="", multiline=True),
                IO.String.Input("name", default=""),
                IO.Combo.Input("mode", options=_MODES),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.String.Output("positive_prompt"),
                IO.String.Output("negative_prompt"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, positive_prompt, negative_prompt, name, mode, pipe=None, metadata=None):
        source_pipe = BubbaPipe.coerce(pipe)
        key = name.strip()
        if not key:
            raise ValueError("Prompt preset name is required.")
        presets = read_store(_STORE)
        if mode == "save":
            positive = positive_prompt.strip() or source_pipe.positive_prompt
            negative = negative_prompt.strip() or source_pipe.negative_prompt
            presets[key] = {"positive": positive, "negative": negative}
            write_store(_STORE, presets)
            info = f"Saved preset '{key}'"
        else:
            if key not in presets:
                raise ValueError(f"Prompt preset not found: {key}")
            positive, negative = presets[key].get("positive", ""), presets[key].get("negative", "")
            info = f"Loaded preset '{key}'"
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            positive_prompt=positive, negative_prompt=negative
        )
        updated_pipe = source_pipe.updated(positive_prompt=positive, negative_prompt=negative, metadata=updated_metadata)
        return IO.NodeOutput(updated_pipe, updated_metadata, positive, negative, info)

    @classmethod
    def fingerprint_inputs(cls, positive_prompt, negative_prompt, name, mode):
        return f"{mode}:{store_stamp(_STORE)}"
