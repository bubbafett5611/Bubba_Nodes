import pytest
import torch

from src.bubba_nodes.nodes import detailer as detailer_module
from src.bubba_nodes.nodes.detailer import BubbaDetailer
from src.bubba_nodes.utils.detailer_types import DetailerDetection


def _args(**overrides):
    args = dict(
        model=object(),
        vae=object(),
        positive=[],
        negative=[],
        image=torch.zeros((2, 8, 8, 3)),
        detector_model_name="bbox/face.pt",
        confidence=0.3,
        mask_dilation=0,
        mask_blur=0,
        inpaint_padding=0,
        force_square_crop=False,
        guide_size=512,
        guide_size_for=True,
        max_size=1024,
        seed=1,
        steps=1,
        cfg=1.0,
        sampler_name="euler",
        scheduler="normal",
        denoise=0.45,
        max_detections=2,
    )
    args.update(overrides)
    return args


def test_parse_label_denoise():
    assert BubbaDetailer._parse_label_denoise("Face: 0.3, hand:0.6\nbad") == {"face": 0.3, "hand": 0.6}
    assert BubbaDetailer._parse_label_denoise("") == {}


def test_mask_detections_resize_and_wrap_batch():
    mask = torch.zeros(2, 4, 4)
    mask[0, 0:2, 0:2] = 1
    first = BubbaDetailer._mask_detections(mask, 0, 8, 8)[0]
    assert first.label == "mask" and first.bbox_xyxy[:2] == (0, 0) and 4 <= first.bbox_xyxy[2] <= 5 and first.mask.shape == (8, 8)
    assert BubbaDetailer._mask_detections(mask, 1, 8, 8) == []
    assert BubbaDetailer._mask_detections(mask, 2, 8, 8)[0].bbox_xyxy == first.bbox_xyxy


def test_use_mask_skips_detector_and_requires_mask(monkeypatch):
    monkeypatch.setattr(detailer_module, "load_detector", lambda name: pytest.fail("detector must not load"))
    seen = []
    monkeypatch.setattr(
        BubbaDetailer,
        "_process_detection",
        classmethod(
            lambda cls, working, det, model, vae, pos, neg, seed, steps, cfg, sampler, sched, denoise, *rest: seen.append(
                (det.label, denoise)
            )
        ),
    )
    mask = torch.zeros(1, 8, 8)
    mask[0, 2:4, 2:4] = 1
    result = BubbaDetailer.execute(**_args(use_mask=True, mask=mask))
    assert seen == [("mask", 0.45), ("mask", 0.45)] and "Mode: mask" in result.result[-1]
    with pytest.raises(ValueError, match="mask"):
        BubbaDetailer.execute(**_args(use_mask=True))


def test_label_denoise_overrides_matching_labels(monkeypatch):
    detections = [
        DetailerDetection("Face", 0.9, (0, 0, 2, 2), torch.ones(8, 8), 64),
        DetailerDetection("hand", 0.9, (0, 0, 2, 2), torch.ones(8, 8), 64),
    ]
    seen = []
    monkeypatch.setattr(detailer_module, "load_detector", lambda name: ("bbox", "face.pt", object()))
    monkeypatch.setattr(BubbaDetailer, "_detect_sample", classmethod(lambda cls, *args: (detections, 0)))
    monkeypatch.setattr(
        BubbaDetailer,
        "_process_detection",
        classmethod(
            lambda cls, working, det, model, vae, pos, neg, seed, steps, cfg, sampler, sched, denoise, *rest: seen.append(
                (det.label, denoise)
            )
        ),
    )
    BubbaDetailer.execute(**_args(image=torch.zeros((1, 8, 8, 3)), label_denoise="face:0.3"))
    assert seen == [("Face", 0.3), ("hand", 0.45)]
