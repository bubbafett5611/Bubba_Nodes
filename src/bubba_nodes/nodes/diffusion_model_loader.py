from __future__ import annotations

from comfy_api.latest import IO

from ..compat.core_nodes import clip_types, weight_dtypes, diffusion_model_names, load_clip, load_diffusion_model, load_vae, vae_names
from ..compat.paths import get_filename_list
from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import fork_latent
from ..utils.checkpointing import checkpoint_display_name
from ..utils.prompting import apply_clip_skip


_NONE_SENTINEL = "None (load model only)"
_NONE_MODEL = "None"


def _clip_choices() -> list[str]:
    try:
        return [_NONE_SENTINEL, *get_filename_list("text_encoders")]
    except Exception:
        return [_NONE_SENTINEL]


def _vae_choices() -> list[str]:
    return [_NONE_SENTINEL, *vae_names()]


class BubbaDiffusionModelLoader(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaDiffusionModelLoader",
            display_name="Bubba Diffusion Model Loader",
            category="Bubba Nodes/Generation",
            description="Loads a diffusion model from ComfyUI's diffusion_models folder and updates the pipe metadata.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Combo.Input("diffusion_model_name", options=diffusion_model_names()),
                IO.Combo.Input("weight_dtype", options=weight_dtypes(), default="default", optional=True, advanced=True),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Model.Output("model"),
                IO.String.Output("diffusion_model_name"),
            ],
        )

    @classmethod
    def execute(cls, diffusion_model_name, weight_dtype="default", pipe=None, metadata=None):
        source_pipe = BubbaPipe.coerce(pipe)
        model = load_diffusion_model(diffusion_model_name, weight_dtype or "default")
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            model_name=checkpoint_display_name(diffusion_model_name),
        )
        updated_pipe = source_pipe.updated(
            model=model,
            positive=None,
            negative=None,
            metadata=updated_metadata,
        )

        return IO.NodeOutput(updated_pipe, updated_metadata, model, str(diffusion_model_name))


class BubbaDiffusionComboLoader(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaDiffusionComboLoader",
            display_name="Bubba Diffusion Combo Loader",
            category="Bubba Nodes/Generation",
            description="Loads a diffusion model with optional external CLIP/text encoder and VAE components.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Combo.Input("diffusion_model_name", options=diffusion_model_names()),
                IO.Combo.Input("clip_name", options=_clip_choices()),
                IO.Combo.Input("vae_name", options=_vae_choices()),
                IO.Combo.Input("weight_dtype", options=weight_dtypes(), default="default", optional=True, advanced=True),
                IO.Combo.Input("clip_type", options=clip_types()),
                IO.Int.Input("clip_skip", default=0, min=0, max=24),
                IO.Combo.Input("clip_device", options=["default", "cpu"], default="default", optional=True, advanced=True),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Model.Output("model"),
                IO.Clip.Output("clip"),
                IO.Vae.Output("vae"),
                IO.String.Output("diffusion_model_name"),
            ],
        )

    @classmethod
    def execute(
        cls,
        diffusion_model_name,
        clip_name,
        vae_name,
        clip_type,
        clip_skip,
        weight_dtype="default",
        pipe=None,
        metadata=None,
        clip_device="default",
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        model = load_diffusion_model(diffusion_model_name, weight_dtype or "default")
        clip = load_clip(clip_name, clip_type, clip_device or "default") if clip_name and clip_name != _NONE_SENTINEL else source_pipe.clip
        vae = load_vae(vae_name) if vae_name and vae_name != _NONE_SENTINEL else source_pipe.vae
        clip, applied_clip_skip = apply_clip_skip(clip, clip_skip)

        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            model_name=checkpoint_display_name(diffusion_model_name),
            clip_skip=applied_clip_skip,
            **{key: value for key, value in (("clip_name", clip_name), ("vae_name", vae_name)) if value and value != _NONE_SENTINEL},
        )
        updated_pipe = source_pipe.updated(
            model=model,
            clip=clip,
            vae=vae,
            positive=None,
            negative=None,
            metadata=updated_metadata,
        )

        return IO.NodeOutput(updated_pipe, updated_metadata, model, clip, vae, str(diffusion_model_name))


class BubbaDiffusionModelCompareLoader(IO.ComfyNode):
    """Load four diffusion models into independent generation pipes."""

    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        diffusion_models = diffusion_model_names()
        choices = [_NONE_MODEL, *(name for name in diffusion_models if name != _NONE_MODEL)]
        first_model = choices[1] if len(choices) > 1 else _NONE_MODEL
        return IO.Schema(
            node_id="BubbaDiffusionModelCompareLoader",
            display_name="Bubba Diffusion Model Compare Loader",
            category="Bubba Nodes/Generation",
            description="Forks an optional source pipe and loads four diffusion models into separate comparison pipes.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Combo.Input("weight_dtype", options=weight_dtypes(), default="default", optional=True, advanced=True),
                IO.Combo.Input("model_1", options=choices, default=first_model),
                IO.Combo.Input("model_2", options=choices, default=_NONE_MODEL),
                IO.Combo.Input("model_3", options=choices, default=_NONE_MODEL),
                IO.Combo.Input("model_4", options=choices, default=_NONE_MODEL),
            ],
            outputs=[
                pipe.Output("pipe_1"),
                pipe.Output("pipe_2"),
                pipe.Output("pipe_3"),
                pipe.Output("pipe_4"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, model_1, model_2, model_3, model_4, weight_dtype="default", pipe=None):
        source_pipe = BubbaPipe.coerce(pipe)
        names = [model_1, model_2, model_3, model_4]
        if not any(name and name != _NONE_MODEL for name in names):
            raise ValueError("Bubba Diffusion Model Compare Loader needs at least one selected model.")
        pipes = []
        display_names = []
        for diffusion_model_name in names:
            if not diffusion_model_name or diffusion_model_name == _NONE_MODEL:
                pipes.append(
                    source_pipe.updated(
                        model=None,
                        latent=fork_latent(source_pipe.latent),
                        metadata=source_pipe.metadata.updated(model_name=""),
                    )
                )
                continue
            model = load_diffusion_model(diffusion_model_name, weight_dtype or "default")
            display_name = checkpoint_display_name(diffusion_model_name)
            metadata = source_pipe.metadata.updated(model_name=display_name)
            pipes.append(
                source_pipe.updated(
                    model=model,
                    latent=fork_latent(source_pipe.latent),
                    metadata=metadata,
                )
            )
            display_names.append(display_name)

        info = "Loaded diffusion model comparison: " + " | ".join(display_names)
        return IO.NodeOutput(*pipes, info)
