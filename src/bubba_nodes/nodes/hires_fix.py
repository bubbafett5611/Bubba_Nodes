import time

from comfy_api.latest import IO

from ..compat.core_nodes import common_ksampler
from ..compat.sampling import common_upscale, sampler_names, scheduler_names
from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.image_ops import decode_latent

_LATENT_UPSCALE_METHODS = ["nearest-exact", "bilinear", "area", "bicubic", "bislerp"]


class BubbaHiresFix(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaHiresFix",
            display_name="Bubba Hires Fix",
            category="Bubba Nodes/Generation",
            description="Upscales the latent, runs a second sampling pass, and decodes when a VAE is available.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Latent.Input("latent", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Model.Input("model", optional=True),
                IO.Vae.Input("vae", optional=True),
                IO.Conditioning.Input("positive", optional=True),
                IO.Conditioning.Input("negative", optional=True),
                IO.Int.Input("seed", default=0, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True),
                IO.Int.Input("steps", default=20, min=1, max=10000),
                IO.Float.Input("cfg", default=8.0, min=0.0, max=100.0, step=0.1, round=0.01),
                IO.Combo.Input("sampler_name", options=sampler_names()),
                IO.Combo.Input("scheduler", options=scheduler_names()),
                IO.Float.Input("denoise", default=0.5, min=0.0, max=1.0, step=0.01),
                IO.Float.Input("scale_by", default=1.5, min=0.1, max=8.0, step=0.05),
                IO.Combo.Input("upscale_method", options=_LATENT_UPSCALE_METHODS),
            ],
            outputs=[
                pipe.Output("pipe"),
                IO.Image.Output("image"),
                IO.Latent.Output("latent"),
                metadata.Output("metadata"),
                IO.String.Output("info"),
            ],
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
        scale_by,
        upscale_method,
        pipe=None,
        latent=None,
        metadata=None,
        model=None,
        vae=None,
        positive=None,
        negative=None,
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_model = resolve_pipe_value(model, source_pipe.model, "model")
        resolved_latent = resolve_pipe_value(latent, source_pipe.latent, "latent")
        resolved_positive = resolve_pipe_value(positive, source_pipe.positive, "positive conditioning")
        resolved_negative = resolve_pipe_value(negative, source_pipe.negative, "negative conditioning")
        resolved_vae = vae if vae is not None else source_pipe.vae

        samples = resolved_latent["samples"]
        width = max(1, round(samples.shape[-1] * scale_by))
        height = max(1, round(samples.shape[-2] * scale_by))
        upscaled = {"samples": common_upscale(samples, width, height, upscale_method, "disabled")}

        start_time = time.perf_counter()
        sampled = common_ksampler(
            resolved_model, seed, steps, cfg, sampler_name, scheduler, resolved_positive, resolved_negative, upscaled, denoise=denoise
        )[0]
        elapsed_seconds = time.perf_counter() - start_time

        existing = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        updated_metadata = existing.updated(
            sampler_time_seconds=existing.sampler_time_seconds + elapsed_seconds,
            seed=seed,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            denoise=denoise,
        )
        image = None
        if resolved_vae is not None:
            image = decode_latent(resolved_vae, sampled)
            updated_metadata = updated_metadata.updated(width=image.shape[2], height=image.shape[1])
        updated_pipe = source_pipe.updated(
            model=resolved_model,
            vae=resolved_vae,
            positive=resolved_positive,
            negative=resolved_negative,
            image=image if image is not None else source_pipe.image,
            mask=None,
            latent=sampled,
            metadata=updated_metadata,
        )
        info = f"Hires {scale_by:g}x ({upscale_method}) to latent {width}x{height}, denoise {denoise:g}, {elapsed_seconds:.3f}s"
        return IO.NodeOutput(updated_pipe, image, sampled, updated_metadata, info)
