import pytest
import torch
import torch.nn.functional as F

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.nodes import image_tools
from src.bubba_nodes.nodes.image_tools import BubbaImageBatchSelect, BubbaImageResize, BubbaMaskOps


@pytest.fixture(autouse=True)
def fake_upscale(monkeypatch):
    monkeypatch.setattr(image_tools, "common_upscale", lambda s, w, h, method, crop: F.interpolate(s, size=(h, w)))


def _resize(pipe, mode, width=64, height=64, scale=2.0):
    return BubbaImageResize.execute(width, height, scale, "bilinear", mode, pipe=pipe).result


def test_resize_modes():
    pipe = BubbaPipe(image=torch.ones(2, 8, 16, 3), mask=torch.ones(2, 8, 16), latent={"samples": 1})
    out_pipe, image, mask = _resize(pipe, "scale_by")
    assert image.shape == (2, 16, 32, 3) and mask.shape == (2, 16, 32) and out_pipe.latent is None
    assert _resize(pipe, "stretch", 20, 10)[1].shape == (2, 10, 20, 3)
    padded = _resize(pipe, "pad", 32, 32)[1]
    assert padded.shape == (2, 32, 32, 3) and padded[0, 0, 0, 0] == 0 and padded[0, 16, 16, 0] == 1


def test_resize_drops_mask_that_never_matched_the_image():
    pipe = BubbaPipe(image=torch.ones(1, 8, 8, 3), mask=torch.ones(1, 4, 4))
    assert _resize(pipe, "scale_by")[2] is None


def test_mask_ops():
    mask = torch.zeros(1, 9, 9)
    mask[0, 4, 4] = 1
    grown = BubbaMaskOps.execute(1, "grow", mask=mask).result[1]
    assert grown.sum() == 9 and BubbaMaskOps.execute(1, "shrink", mask=grown).result[1].sum() == 1
    assert BubbaMaskOps.execute(0, "invert", mask=mask).result[1].sum() == 80
    blurred = BubbaMaskOps.execute(2, "blur", mask=mask).result[1]
    assert blurred.shape == mask.shape and 0 < blurred.max() < 1 and torch.isclose(blurred.sum(), torch.tensor(1.0), atol=1e-4)
    assert BubbaMaskOps.execute(0, "threshold", mask=torch.tensor([[[0.4, 0.6]]])).result[1].tolist() == [[[0.0, 1.0]]]


def test_mask_ops_requires_mask():
    with pytest.raises(ValueError, match="mask"):
        BubbaMaskOps.execute(1, "grow")


def test_batch_select_slices_image_and_mask():
    pipe = BubbaPipe(image=torch.arange(4.0).view(4, 1, 1, 1).expand(4, 2, 2, 3), mask=torch.arange(4.0).view(4, 1, 1).expand(4, 2, 2))
    out_pipe, image, mask = BubbaImageBatchSelect.execute(1, 2, pipe=pipe).result
    assert image[:, 0, 0, 0].tolist() == [1.0, 2.0] and mask[:, 0, 0].tolist() == [1.0, 2.0] and out_pipe.image is image
    assert BubbaImageBatchSelect.execute(-1, 5, pipe=pipe).result[1][:, 0, 0, 0].tolist() == [3.0]
    assert BubbaImageBatchSelect.execute(99, 1, pipe=pipe).result[1][:, 0, 0, 0].tolist() == [3.0]
