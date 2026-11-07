import pytest
import torch

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes.vae_codec import BubbaVAEDecode, BubbaVAEEncode


class _Vae:
    def __init__(self):
        self.calls = []

    def encode(self, pixels):
        self.calls.append(("encode", pixels.shape[-1]))
        return torch.zeros(pixels.shape[0], 4, pixels.shape[1] // 8, pixels.shape[2] // 8)

    def encode_tiled(self, pixels, tile_x, tile_y, overlap):
        self.calls.append(("encode_tiled", tile_x, overlap))
        return self.encode(pixels)

    def decode(self, samples):
        self.calls.append(("decode",))
        return torch.zeros(samples.shape[0], samples.shape[2] * 8, samples.shape[3] * 8, 3)

    def decode_tiled(self, samples, tile_x, tile_y, overlap):
        self.calls.append(("decode_tiled", tile_x, overlap))
        return self.decode(samples)


def test_encode_uses_pipe_image_and_attaches_mask():
    vae = _Vae()
    image = torch.zeros(1, 16, 24, 4)
    pipe = BubbaPipe(vae=vae, image=image)
    mask = torch.ones(16, 24)
    out_pipe, latent, metadata = BubbaVAEEncode.execute(0, pipe=pipe, mask=mask).result
    assert vae.calls == [("encode", 3)]
    assert latent["samples"].shape == (1, 4, 2, 3)
    assert latent["noise_mask"].shape == (1, 1, 16, 24)
    assert out_pipe.latent is latent and out_pipe.mask is mask
    assert (metadata.width, metadata.height) == (24, 16)


def test_tiled_encode_and_decode():
    vae = _Vae()
    pipe = BubbaPipe(vae=vae, image=torch.zeros(1, 16, 24, 3))
    pipe, latent, _ = BubbaVAEEncode.execute(512, pipe=pipe).result
    pipe, image, metadata = BubbaVAEDecode.execute(256, pipe=pipe).result
    assert ("encode_tiled", 512, 64) in vae.calls and ("decode_tiled", 256, 32) in vae.calls
    assert pipe.image is image and (metadata.width, metadata.height) == (24, 16)


def test_missing_vae_or_latent_is_a_clear_error():
    with pytest.raises(ValueError):
        BubbaVAEDecode.execute(0, pipe=BubbaPipe(vae=_Vae()))
    with pytest.raises(ValueError):
        BubbaVAEEncode.execute(0, pipe=BubbaPipe(image=torch.zeros(1, 8, 8, 3)))
