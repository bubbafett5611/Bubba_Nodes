from comfy_api.latest import IO

from ..models import BubbaPipe


class BubbaPipeSwitch(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaPipeSwitch",
            display_name="Bubba Pipe Switch",
            category="Bubba Nodes/Pipe",
            description="Passes pipe A, or pipe B when use_b is on. Only the chosen branch is evaluated.",
            inputs=[
                pipe.Input("pipe", lazy=True, optional=True),
                pipe.Input("pipe_b", lazy=True, optional=True),
                IO.Boolean.Input("use_b", default=False),
            ],
            outputs=[pipe.Output("pipe")],
        )

    @classmethod
    def check_lazy_status(cls, use_b, pipe=None, pipe_b=None):
        return ["pipe_b"] if use_b else ["pipe"]

    @classmethod
    def execute(cls, use_b, pipe=None, pipe_b=None):
        return IO.NodeOutput(BubbaPipe.coerce(pipe_b if use_b else pipe))
