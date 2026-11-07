import pytest
import torch

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes import k_sampler
from src.bubba_nodes.nodes.k_sampler import BubbaKSampler


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake(model, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, *, denoise=1.0, **window):
        seen.append((latent, window))
        return (latent,)

    monkeypatch.setattr(k_sampler, "common_ksampler", fake)
    return seen


def _pipe(mask=None):
    return BubbaPipe(model=object(), positive=[], negative=[], latent={"samples": torch.zeros(1, 4, 8, 8)}, mask=mask)


def _run(pipe, **kwargs):
    return BubbaKSampler.execute(1, 20, 7.0, "euler", "normal", pipe=pipe, **kwargs).result


def test_defaults_pass_no_window(calls):
    _run(_pipe(mask=torch.ones(1, 64, 64)))
    latent, window = calls[0]
    assert window == {} and "noise_mask" not in latent


def test_step_window_and_leftover_noise(calls):
    _run(_pipe(), start_step=5, end_step=12, add_noise=False, return_leftover_noise=True)
    assert calls[0][1] == {"disable_noise": True, "start_step": 5, "last_step": 12, "force_full_denoise": False}
    _run(_pipe(), end_step=10)
    assert calls[1][1] == {"last_step": 10, "force_full_denoise": True}


def test_use_mask_sets_noise_mask_without_mutating_pipe(calls):
    pipe = _pipe(mask=torch.ones(1, 64, 64))
    out_pipe = _run(pipe, use_mask=True)[0]
    latent, _ = calls[0]
    assert latent["noise_mask"].shape == (1, 1, 64, 64) and "noise_mask" not in pipe.latent
    assert out_pipe.mask is pipe.mask


def test_use_mask_without_mask_errors(calls):
    with pytest.raises(ValueError, match="mask"):
        _run(_pipe(), use_mask=True)
