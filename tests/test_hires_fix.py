import pytest
import torch

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes import hires_fix
from src.bubba_nodes.nodes.hires_fix import BubbaHiresFix


class _Vae:
    def decode(self, samples):
        return torch.zeros(samples.shape[0], samples.shape[2] * 8, samples.shape[3] * 8, 3)


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_ksampler(model, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, *, denoise=1.0):
        seen.append((latent["samples"].shape, seed, denoise))
        return (latent,)

    monkeypatch.setattr(hires_fix, "common_ksampler", fake_ksampler)
    monkeypatch.setattr(hires_fix, "common_upscale", lambda s, w, h, method, crop: torch.zeros(s.shape[0], s.shape[1], h, w))
    return seen


def _pipe(vae=None):
    return BubbaPipe(
        model=object(),
        vae=vae,
        positive=[],
        negative=[],
        latent={"samples": torch.zeros(1, 4, 8, 12)},
        metadata=BubbaMetadata(sampler_time_seconds=1.0),
    )


def test_hires_pass_updates_pipe(calls):
    pipe, image, latent, metadata, info = BubbaHiresFix.execute(
        7, 15, 6.0, "euler", "karras", 0.4, 2.0, "bilinear", pipe=_pipe(_Vae())
    ).result
    assert calls == [(torch.Size([1, 4, 16, 24]), 7, 0.4)]
    assert image.shape == (1, 128, 192, 3) and pipe.image is image and pipe.latent is latent
    assert (metadata.width, metadata.height, metadata.seed, metadata.steps, metadata.denoise) == (192, 128, 7, 15, 0.4)
    assert metadata.sampler_time_seconds > 1.0
    assert "2x" in info


def test_hires_without_vae_keeps_existing_image(calls):
    pipe, image, latent, _, _ = BubbaHiresFix.execute(0, 20, 8.0, "euler", "karras", 0.5, 1.5, "bilinear", pipe=_pipe()).result
    assert image is None and latent["samples"].shape == (1, 4, 12, 18)
