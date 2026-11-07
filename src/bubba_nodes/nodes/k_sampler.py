import time
from comfy_api.latest import IO

from ..compat.core_nodes import common_ksampler
from ..compat.sampling import sampler_names, scheduler_names
from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.image_ops import decode_latent


class BubbaKSampler(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaKSampler",
            display_name="Bubba KSampler",
            category="Bubba Nodes/Generation",
            description="Runs KSampler, decodes when a VAE is available, and updates generation metadata.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Mask.Input("mask", optional=True, tooltip="Inpaint mask, used when use_mask is on. Falls back to the pipe mask."),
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
                IO.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.01),
                IO.Int.Input(
                    "start_step",
                    default=0,
                    min=0,
                    max=10000,
                    tooltip="First step to run. Use with add_noise off to continue a partial run.",
                ),
                IO.Int.Input("end_step", default=-1, min=-1, max=10000, tooltip="Step to stop at; -1 runs to the end."),
                IO.Boolean.Input("add_noise", default=True),
                IO.Boolean.Input(
                    "return_leftover_noise",
                    default=False,
                    tooltip="Keep remaining noise so a second sampler (e.g. a refiner model) can finish the run.",
                ),
                IO.Boolean.Input("use_mask", default=False, tooltip="Sample only inside the mask."),
            ],
            outputs=[
                pipe.Output("pipe"),
                IO.Image.Output("image"),
                IO.Latent.Output("latent"),
                metadata.Output("metadata"),
                IO.String.Output("info"),
            ],
        )

    @staticmethod
    def _format_info(elapsed_seconds, seed, steps, cfg, sampler_name, scheduler, denoise):
        return (
            f"Time: {elapsed_seconds:.3f}s  Seed: {seed}  Steps: {steps}  CFG: {cfg}"
            f"  Sampler: {sampler_name}  Scheduler: {scheduler}  Denoise: {denoise}"
        )

    @classmethod
    def execute(
        cls,
        seed,
        steps,
        cfg,
        sampler_name,
        scheduler,
        denoise=1.0,
        start_step=0,
        end_step=-1,
        add_noise=True,
        return_leftover_noise=False,
        use_mask=False,
        pipe=None,
        mask=None,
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
        window = {}
        if not add_noise:
            window["disable_noise"] = True
        if start_step > 0:
            window["start_step"] = start_step
        if end_step >= 0:
            window["last_step"] = end_step
        if return_leftover_noise:
            window["force_full_denoise"] = False
        elif window:
            window["force_full_denoise"] = True
        resolved_mask = mask if mask is not None else source_pipe.mask
        if use_mask:
            resolved_mask = resolve_pipe_value(resolved_mask, None, "mask")
            resolved_latent = {
                **resolved_latent,
                "noise_mask": resolved_mask.reshape((-1, 1, resolved_mask.shape[-2], resolved_mask.shape[-1])),
            }
        start_time = time.perf_counter()
        latent = common_ksampler(
            resolved_model,
            seed,
            steps,
            cfg,
            sampler_name,
            scheduler,
            resolved_positive,
            resolved_negative,
            resolved_latent,
            denoise=denoise,
            **window,
        )[0]
        elapsed_seconds = time.perf_counter() - start_time
        info = cls._format_info(
            elapsed_seconds,
            seed,
            steps,
            cfg,
            sampler_name,
            scheduler,
            denoise,
        )
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            sampler_time_seconds=elapsed_seconds,
            seed=seed,
            steps=steps,
            cfg=cfg,
            sampler_name=sampler_name,
            scheduler=scheduler,
            denoise=denoise,
        )
        image = None
        if resolved_vae is not None:
            image = decode_latent(resolved_vae, latent)
        if image is not None:
            updated_metadata = updated_metadata.updated(width=image.shape[2], height=image.shape[1])
        updated_pipe = source_pipe.updated(
            model=resolved_model,
            vae=resolved_vae,
            positive=resolved_positive,
            negative=resolved_negative,
            image=image if image is not None else source_pipe.image,
            mask=resolved_mask,
            latent=latent,
            metadata=updated_metadata,
        )
        return IO.NodeOutput(updated_pipe, image, latent, updated_metadata, info)
