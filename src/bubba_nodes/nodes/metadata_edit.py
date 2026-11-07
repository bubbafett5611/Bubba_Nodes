from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe


class BubbaMetadataEdit(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaMetadataEdit",
            display_name="Bubba Metadata Edit",
            category="Bubba Nodes/Metadata",
            description="Overrides metadata fields. Empty text fields and a seed of -1 leave the existing value unchanged.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.String.Input("notes", default="", multiline=True),
                IO.String.Input("save_prefix", default=""),
                IO.Int.Input("seed", default=-1, min=-1, max=0xFFFFFFFFFFFFFFFF),
                IO.String.Input("model_name", default=""),
                IO.String.Input("vae_name", default=""),
                IO.String.Input("clip_name", default=""),
                IO.Combo.Input("notes_mode", options=["Replace", "Append", "Clear"], default="Replace"),
                IO.Boolean.Input("clear_loras", default=False),
                IO.Boolean.Input(
                    "clear_generation",
                    default=False,
                    tooltip="Reset model, sampler, size, and LoRA fields. Prompts, notes, and save prefix are kept.",
                ),
            ],
            outputs=[pipe.Output("pipe"), metadata.Output("metadata")],
        )

    @classmethod
    def execute(
        cls,
        notes,
        save_prefix,
        seed,
        model_name,
        vae_name,
        clip_name,
        notes_mode,
        clear_loras,
        clear_generation=False,
        pipe=None,
        metadata=None,
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        existing = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        if clear_generation:
            kept = {key: getattr(existing, key) for key in ("positive_prompt", "negative_prompt", "notes", "save_prefix")}
            existing = BubbaMetadata(**kept)
        changes = {
            key: value.strip()
            for key, value in (("save_prefix", save_prefix), ("model_name", model_name), ("vae_name", vae_name), ("clip_name", clip_name))
            if value.strip()
        }
        if seed >= 0:
            changes["seed"] = seed
        if notes_mode == "Clear":
            changes["notes"] = ""
        elif notes.strip():
            changes["notes"] = f"{existing.notes}\n{notes.strip()}".strip() if notes_mode == "Append" else notes.strip()
        if clear_loras:
            changes.update(loras=[], lora_strengths=[])
        updated_metadata = existing.updated(**changes)
        return IO.NodeOutput(source_pipe.updated(metadata=updated_metadata), updated_metadata)
