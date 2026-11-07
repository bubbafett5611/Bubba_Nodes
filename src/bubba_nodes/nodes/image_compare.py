from comfy_api.latest import IO, UI

from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value


class BubbaImageCompare(IO.ComfyNode):
    """Pipe-aware image comparison using ComfyUI's native widget."""

    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaImageCompare",
            display_name="Bubba Image Compare",
            category="Bubba Nodes/Image",
            description="Compare images with the native ComfyUI comparison widget.",
            inputs=[
                pipe.Input("pipe_a", optional=True),
                pipe.Input("pipe_b", optional=True),
                IO.Image.Input("image_a", optional=True),
                IO.Image.Input("image_b", optional=True),
                IO.ImageCompare.Input("compare_view"),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, pipe_a=None, pipe_b=None, image_a=None, image_b=None, compare_view=None):
        result = {}
        for label, pipe, image in (("a", pipe_a, image_a), ("b", pipe_b, image_b)):
            source = BubbaPipe.coerce(pipe)
            resolved = resolve_pipe_value(image, source.image, f"image_{label}")
            result[f"{label}_images"] = UI.PreviewImage(resolved, cls=cls).as_dict()["images"] if len(resolved) else []
        return IO.NodeOutput(ui=result)
