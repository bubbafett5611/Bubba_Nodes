from pathlib import Path

import numpy as np
import pytest
import torch

from src.bubba_nodes.nodes import detailer as detailer_module
from src.bubba_nodes.nodes.detailer import BubbaDetailer
from src.bubba_nodes.utils import sam_models
from src.bubba_nodes.utils.detailer_types import DetailerDetection

REAL_CHECKPOINT = Path(__file__).resolve().parents[3] / "models" / "sams" / "sam_vit_b_01ec64.pth"


@pytest.fixture
def sam_dir(tmp_path, monkeypatch):
    for name in ("sam_vit_b_01ec64.pth", "sam_vit_h_4b8939.pth", "notes.txt", "other.pth"):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(sam_models, "sam_roots", lambda: [tmp_path])
    return tmp_path


def test_discovery_lists_only_recognized_checkpoints(sam_dir):
    assert sam_models.discover_sam_models() == ["sam_vit_b_01ec64.pth", "sam_vit_h_4b8939.pth"]
    assert sam_models.sam_dropdown_values()[0] == "None"


def test_resolve_picks_architecture_and_rejects_bad_names(sam_dir):
    assert sam_models.resolve_sam_path("sam_vit_h_4b8939.pth") == ("vit_h", sam_dir / "sam_vit_h_4b8939.pth")
    for bad in ("../sam_vit_b_01ec64.pth", "other.pth", "sam_vit_b.txt"):
        with pytest.raises(ValueError, match="Invalid SAM model"):
            sam_models.resolve_sam_path(bad)
    with pytest.raises(FileNotFoundError):
        sam_models.resolve_sam_path("sam_vit_l_missing.pth")


class _Result:
    def __init__(self, masks):
        self.masks = type("M", (), {"data": masks})() if masks is not None else None


def test_segment_boxes_pads_missing_masks():
    predictor = lambda source, bboxes: [_Result(torch.ones(1, 4, 4, dtype=torch.bool))]
    masks = sam_models.segment_boxes(predictor, np.zeros((4, 4, 3), np.uint8), [(0, 0, 2, 2), (1, 1, 3, 3)])
    assert masks[0].shape == (4, 4) and masks[0].dtype == torch.float32 and masks[1] is None
    assert sam_models.segment_boxes(lambda source, bboxes: [_Result(None)], np.zeros((4, 4, 3), np.uint8), [(0, 0, 1, 1)]) == [None]


def test_refine_replaces_masks_and_keeps_detector_mask_on_empty_result(monkeypatch):
    tight = torch.zeros(8, 8)
    tight[2:4, 2:4] = 1
    monkeypatch.setattr(detailer_module, "segment_boxes", lambda predictor, image, boxes: [tight, torch.zeros(8, 8), None])
    boxes = [DetailerDetection("face", 0.9, (0, 0, 6, 6), torch.ones(8, 8), 64) for _ in range(3)]
    refined = BubbaDetailer._refine_with_sam(object(), torch.zeros(1, 8, 8, 3), boxes)
    assert refined[0].mask is tight and refined[0].area == 4 and refined[0].label == "face"
    assert refined[1] is boxes[1] and refined[2] is boxes[2]


def test_execute_loads_sam_once_and_skips_it_in_mask_mode(monkeypatch):
    loaded = []
    monkeypatch.setattr(detailer_module, "load_detector", lambda name: ("bbox", "face.pt", object()))
    monkeypatch.setattr(detailer_module, "load_sam_predictor", lambda name: loaded.append(name) or "predictor")
    detection = DetailerDetection("face", 0.9, (0, 0, 4, 4), torch.ones(8, 8), 64)
    monkeypatch.setattr(BubbaDetailer, "_detect_sample", classmethod(lambda cls, *args: ([detection], 0)))
    refined = []
    monkeypatch.setattr(
        BubbaDetailer, "_refine_with_sam", classmethod(lambda cls, predictor, image, found: refined.append(predictor) or found)
    )
    monkeypatch.setattr(BubbaDetailer, "_process_detection", classmethod(lambda cls, *args: None))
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
    info = BubbaDetailer.execute(**args, sam_model="sam_vit_b_01ec64.pth").result[-1]
    assert loaded == ["sam_vit_b_01ec64.pth"] and refined == ["predictor", "predictor"] and info.endswith("SAM: sam_vit_b_01ec64.pth")
    BubbaDetailer.execute(**args)
    assert loaded == ["sam_vit_b_01ec64.pth"] and len(refined) == 2
    mask = torch.zeros(1, 8, 8)
    mask[0, 2:4, 2:4] = 1
    BubbaDetailer.execute(**args, sam_model="sam_vit_b_01ec64.pth", use_mask=True, mask=mask)
    assert len(loaded) == 1


@pytest.mark.skipif(not REAL_CHECKPOINT.is_file(), reason="SAM ViT-B checkpoint not installed")
def test_real_checkpoint_segments_a_loose_box(monkeypatch):
    monkeypatch.setattr(sam_models, "sam_roots", lambda: [REAL_CHECKPOINT.parent])
    predictor = sam_models.load_sam_predictor(REAL_CHECKPOINT.name)
    image = np.zeros((256, 256, 3), np.uint8)
    image[80:180, 60:200] = 255
    mask = sam_models.segment_boxes(predictor, image, [(40, 60, 220, 200)])[0]
    assert mask.shape == (256, 256) and abs(int(mask.sum()) - 100 * 140) < 500
