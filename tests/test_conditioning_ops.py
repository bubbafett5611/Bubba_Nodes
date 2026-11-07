import pytest
import torch

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.conditioning_ops import BubbaConditioningOps


def _cond(length, value=1.0):
    return [[torch.full((1, length, 4), value), {"pooled_output": torch.ones(1, 4)}]]


def _run(mode, pipe=None, target="positive", extra=None, **kwargs):
    args = dict(width=256, height=128, x=64, y=32, strength=0.5)
    return BubbaConditioningOps.execute(target=target, mode=mode, pipe=pipe, extra=extra, **args, **kwargs).result


def test_combine_and_concat():
    pipe = BubbaPipe(positive=_cond(2), negative=_cond(3))
    out_pipe, positive, negative = _run("combine", pipe, extra=_cond(5))
    assert len(positive) == 2 and negative is pipe.negative and out_pipe.positive is positive
    _, positive, _ = _run("concat", pipe, extra=_cond(5))
    assert positive[0][0].shape == (1, 7, 4)


def test_zero_out_keeps_source_untouched():
    pipe = BubbaPipe(positive=_cond(2), negative=_cond(2))
    _, _, negative = _run("zero_out", pipe, target="negative")
    assert not negative[0][0].any() and not negative[0][1]["pooled_output"].any()
    assert pipe.negative[0][0].all() and pipe.negative[0][1]["pooled_output"].all()


def test_set_area_uses_latent_units():
    _, positive, _ = _run("set_area", BubbaPipe(positive=_cond(2)))
    assert positive[0][1]["area"] == (16, 32, 4, 8) and positive[0][1]["strength"] == 0.5


def test_combine_requires_extra():
    with pytest.raises(ValueError, match="extra"):
        _run("combine", BubbaPipe(positive=_cond(2)))
