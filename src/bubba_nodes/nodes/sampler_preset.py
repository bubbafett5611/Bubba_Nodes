from __future__ import annotations

from comfy_api.latest import IO

from ..compat.sampling import sampler_names, scheduler_names
from ..models import BubbaMetadata, BubbaPipe
from ..utils.preset_store import read_store, store_stamp, write_store

_MODES = ["use_values", "save", "load", "from_metadata"]
_STORE = "sampler_presets.json"


class BubbaSamplerPreset(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaSamplerPreset",
            display_name="Bubba Sampler Preset",
            category="Bubba Nodes/Workflow",
            description=(
                "Sampler settings from the widgets, a named saved preset, or the metadata of a loaded image. "
                "from_metadata keeps the widget value for any setting the metadata lacks."
            ),
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.String.Input("name", default="", tooltip="Preset name for save and load."),
                IO.Int.Input("seed", default=0, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True),
                IO.Int.Input("steps", default=20, min=1, max=10000),
                IO.Float.Input("cfg", default=8.0, min=0.0, max=100.0, step=0.1, round=0.01),
                IO.Combo.Input("sampler_name", options=sampler_names()),
                IO.Combo.Input("scheduler", options=scheduler_names()),
                IO.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.01),
                IO.Combo.Input("mode", options=_MODES),
            ],
            outputs=[
                IO.Int.Output("seed"),
                IO.Int.Output("steps"),
                IO.Float.Output("cfg"),
                IO.Combo.Output("sampler_name"),
                IO.Combo.Output("scheduler"),
                IO.Float.Output("denoise"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, name, seed, steps, cfg, sampler_name, scheduler, denoise, mode, pipe=None, metadata=None):
        settings = {"steps": steps, "cfg": cfg, "sampler_name": sampler_name, "scheduler": scheduler, "denoise": denoise}
        info = "Sampler settings from widgets"
        if mode in ("save", "load"):
            key = name.strip()
            if not key:
                raise ValueError("Sampler preset name is required.")
            presets = read_store(_STORE)
            if mode == "save":
                presets[key] = settings
                write_store(_STORE, presets)
                info = f"Saved sampler preset '{key}'"
            else:
                if key not in presets:
                    raise ValueError(f"Sampler preset not found: {key}")
                settings = {**settings, **presets[key]}
                info = f"Loaded sampler preset '{key}'"
        elif mode == "from_metadata":
            source = BubbaMetadata.coerce(metadata if metadata is not None else BubbaPipe.coerce(pipe).metadata)
            found = {
                "steps": source.steps,
                "cfg": source.cfg,
                "sampler_name": source.sampler_name,
                "scheduler": source.scheduler,
                "denoise": source.denoise,
            }
            settings = {key: found[key] or value for key, value in settings.items()}
            seed = source.seed or seed
            info = "Sampler settings from metadata"
        return IO.NodeOutput(
            int(seed),
            int(settings["steps"]),
            float(settings["cfg"]),
            settings["sampler_name"],
            settings["scheduler"],
            float(settings["denoise"]),
            info,
        )

    @classmethod
    def fingerprint_inputs(cls, name, seed, steps, cfg, sampler_name, scheduler, denoise, mode):
        return f"{mode}:{store_stamp(_STORE)}"
