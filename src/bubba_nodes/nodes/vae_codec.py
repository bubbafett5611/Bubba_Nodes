from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.image_ops import decode_latent


class BubbaVAEEncode(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaVAEEncode",
            display_name="Bubba VAE Encode",
            category="Bubba Nodes/Generation",
            description="Encodes the image into the pipe latent, optionally attaching a mask as the latent noise mask for inpainting.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                IO.Mask.Input("mask", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Vae.Input("vae", optional=True),
                IO.Int.Input(
                    "tile_size",
                    default=0,
                    min=0,
                    max=4096,
                    step=64,
                    tooltip="0 encodes in one pass; otherwise encodes in tiles of this size.",
                ),
            ],
            outputs=[pipe.Output("pipe"), IO.Latent.Output("latent"), metadata.Output("metadata")],
        )

    @classmethod
    def execute(cls, tile_size, pipe=None, image=None, mask=None, metadata=None, vae=None):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_image = resolve_pipe_value(image, source_pipe.image, "image")
        resolved_vae = resolve_pipe_value(vae, source_pipe.vae, "vae")
        resolved_mask = mask if mask is not None else source_pipe.mask
        pixels = resolved_image[:, :, :, :3]
        if tile_size > 0:
            samples = resolved_vae.encode_tiled(pixels, tile_x=tile_size, tile_y=tile_size, overlap=tile_size // 8)
        else:
            samples = resolved_vae.encode(pixels)
        latent = {"samples": samples}
        if resolved_mask is not None:
            latent["noise_mask"] = resolved_mask.reshape((-1, 1, resolved_mask.shape[-2], resolved_mask.shape[-1]))
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            width=resolved_image.shape[2], height=resolved_image.shape[1]
        )
        updated_pipe = source_pipe.updated(
            vae=resolved_vae, image=resolved_image, mask=resolved_mask, latent=latent, metadata=updated_metadata
        )
        return IO.NodeOutput(updated_pipe, latent, updated_metadata)


class BubbaVAEDecode(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaVAEDecode",
            display_name="Bubba VAE Decode",
            category="Bubba Nodes/Generation",
            description="Decodes the pipe latent into the pipe image.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Latent.Input("latent", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Vae.Input("vae", optional=True),
                IO.Int.Input(
                    "tile_size",
                    default=0,
                    min=0,
                    max=4096,
                    step=64,
                    tooltip="0 decodes in one pass; otherwise decodes in tiles of this size.",
                ),
            ],
            outputs=[pipe.Output("pipe"), IO.Image.Output("image"), metadata.Output("metadata")],
        )

    @classmethod
    def execute(cls, tile_size, pipe=None, latent=None, metadata=None, vae=None):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_latent = resolve_pipe_value(latent, source_pipe.latent, "latent")
        resolved_vae = resolve_pipe_value(vae, source_pipe.vae, "vae")
        image = decode_latent(resolved_vae, resolved_latent, tile_size)
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(
            width=image.shape[2], height=image.shape[1]
        )
        updated_pipe = source_pipe.updated(vae=resolved_vae, latent=resolved_latent, image=image, metadata=updated_metadata)
        return IO.NodeOutput(updated_pipe, image, updated_metadata)
