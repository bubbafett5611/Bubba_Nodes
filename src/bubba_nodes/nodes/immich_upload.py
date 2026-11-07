from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..server.immich import stage_images, send_staged_payload


class BubbaImmichUpload(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaImmichUpload",
            display_name="Bubba Immich Upload",
            category="Bubba Nodes/Image/Send",
            description="Captures images for manual upload to Immich, or uploads automatically using Bubba settings.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Boolean.Input("auto_upload", default=False),
            ],
            outputs=[pipe.Output("pipe"), metadata.Output("metadata"), IO.String.Output("info")],
            hidden=[IO.Hidden.unique_id],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, pipe=None, image=None, metadata=None, auto_upload=False):
        source = BubbaPipe.coerce(pipe)
        images = resolve_pipe_value(image, source.image, "image")
        metadata = BubbaMetadata.coerce(metadata if metadata is not None else source.metadata)
        staging_id = str(cls.hidden.unique_id if cls.hidden is not None else "").strip()
        if not staging_id:
            raise ValueError("Immich upload node is missing its ComfyUI node ID.")
        count = stage_images(staging_id, images, metadata)
        status = "staged"
        info = f"Captured {count} image(s) for Immich."
        if auto_upload:
            try:
                result = send_staged_payload(staging_id)
                status = "sent"
                info = f"Uploaded {result['image_count']} image(s) to Immich."
            except Exception as error:
                status = "error"
                info = f"Immich upload failed; captured images remain available: {error}"
        return IO.NodeOutput(
            source.updated(image=images, metadata=metadata),
            metadata,
            info,
            ui={"immich_status": [status], "immich_info": [info], "immich_staging_id": [staging_id]},
        )
