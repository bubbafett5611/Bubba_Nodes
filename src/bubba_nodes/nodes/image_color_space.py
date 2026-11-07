import torch
from comfy_api.latest import IO

from ..compat.core_nodes import convert_image_color_space, image_color_spaces
from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value


class BubbaImageColorSpace(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="BubbaImageColorSpace",
            display_name="Bubba Image Color Space",
            category="Bubba Nodes/Image",
            description="Explicit core-backed color conversion. Convert HDR to sRGB before SDR-only pixel operations.",
            inputs=[
                IO.Custom("BUBBA_PIPE").Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                IO.Combo.Input("source", options=image_color_spaces(), default="sRGB"),
                IO.Combo.Input("destination", options=image_color_spaces(), default="sRGB"),
            ],
            outputs=[IO.Custom("BUBBA_PIPE").Output("pipe"), IO.Image.Output("image")],
        )

    @classmethod
    def execute(cls, source="sRGB", destination="sRGB", pipe=None, image=None):
        state = BubbaPipe.coerce(pipe)
        resolved = resolve_pipe_value(image, state.image, "image")
        if (
            not isinstance(resolved, torch.Tensor)
            or not resolved.is_floating_point()
            or resolved.ndim != 4
            or resolved.shape[-1] not in (3, 4)
            or any(size == 0 for size in resolved.shape)
            or not torch.isfinite(resolved).all()
        ):
            raise ValueError("Color conversion requires a nonempty finite floating-point RGB or RGBA batch.")
        if source not in image_color_spaces() or destination not in image_color_spaces():
            raise ValueError("Unknown source or destination color space.")
        output = convert_image_color_space(resolved, source, destination)
        mask = state.mask if resolved is state.image else None
        return IO.NodeOutput(state.updated(image=output, mask=mask, latent=None), output)
