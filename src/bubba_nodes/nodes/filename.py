from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..utils.paths import DEFAULT_SAVE_PREFIX, sanitize_relative_save_prefix


class BubbaFilename(IO.ComfyNode):
    """Sets a sanitized relative save prefix on the metadata and pipe.

    The node id stays ``BubbaFilename`` so saved workflows keep loading. Older
    workflows stored two widget values here; ComfyUI maps the first one onto
    ``name`` and drops the second.
    """

    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaFilename",
            display_name="Bubba Filename",
            category="Bubba Nodes/Workflow",
            description="Sets the save prefix (file name, optionally with folders) on the metadata and pipe.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.String.Input(
                    "name",
                    default=DEFAULT_SAVE_PREFIX,
                    tooltip="File name for saved images. Slashes add folders, which Bubba Save Image only uses with folder_layout = save_prefix.",
                ),
            ],
            outputs=[pipe.Output("pipe"), metadata.Output("metadata"), IO.String.Output("save_prefix")],
        )

    @classmethod
    def execute(cls, name, pipe=None, metadata=None):
        source_pipe = BubbaPipe.coerce(pipe)
        save_prefix = sanitize_relative_save_prefix(name)
        updated_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata).updated(save_prefix=save_prefix)
        return IO.NodeOutput(source_pipe.updated(metadata=updated_metadata), updated_metadata, save_prefix)
