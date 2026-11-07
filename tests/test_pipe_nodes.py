import pytest

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes import pipe_text_encode
from src.bubba_nodes.nodes.pipe_switch import BubbaPipeSwitch
from src.bubba_nodes.nodes.pipe_text_encode import BubbaPipeTextEncode


class _Clip:
    def __init__(self, layer=None):
        self.layer = layer

    def clone(self):
        return _Clip(self.layer)

    def clip_layer(self, layer):
        self.layer = layer


def test_switch_selects_branch_and_requests_only_it():
    a, b = BubbaPipe(positive_prompt="a"), BubbaPipe(positive_prompt="b")
    assert BubbaPipeSwitch.execute(False, pipe=a, pipe_b=b).result[0] is a
    assert BubbaPipeSwitch.execute(True, pipe=a, pipe_b=b).result[0] is b
    assert BubbaPipeSwitch.check_lazy_status(True) == ["pipe_b"]
    assert BubbaPipeSwitch.check_lazy_status(False) == ["pipe"]


@pytest.fixture
def encoded(monkeypatch):
    monkeypatch.setattr(pipe_text_encode, "encode_conditioning", lambda clip, text: [(text, clip.layer)])


def test_text_encode_uses_pipe_prompts_and_writes_back(encoded):
    pipe = BubbaPipe(clip=_Clip(), positive_prompt="cat", negative_prompt="blur")
    out_pipe, metadata, positive, negative = BubbaPipeTextEncode.execute("", "", 2, pipe=pipe).result
    assert positive == [("cat", -2)] and negative == [("blur", -2)]
    assert out_pipe.positive == positive and out_pipe.clip.layer == -2 and pipe.clip.layer is None
    assert (metadata.positive_prompt, metadata.negative_prompt, metadata.clip_skip) == ("cat", "blur", 2)


def test_text_encode_explicit_text_overrides_pipe(encoded):
    pipe = BubbaPipe(clip=_Clip(), positive_prompt="cat", metadata=BubbaMetadata(clip_skip=1))
    out_pipe, metadata, positive, _ = BubbaPipeTextEncode.execute(" dog ", "", 0, pipe=pipe).result
    assert positive == [("dog", None)] and out_pipe.positive_prompt == "dog" and metadata.clip_skip == 1


def test_text_encode_requires_clip():
    with pytest.raises(ValueError, match="clip"):
        BubbaPipeTextEncode.execute("x", "", 0, pipe=BubbaPipe())
