import torch
from PIL import Image

import src.bubba_nodes.nodes.save_image as save_image_module
from src.bubba_nodes.models import BubbaMetadata
from src.bubba_nodes.nodes.save_image import BubbaSaveImage
from src.bubba_nodes.utils import content_rating
from src.bubba_nodes.utils.nsfw_detect import classify, resolve_options


class _Ensemble:
    def __init__(self, regions):
        self.regions = regions

    def analyze(self, image):
        return list(self.regions[image.getpixel((0, 0))[0] > 127])


class _Boxes:
    def __init__(self, boxes, conf):
        self.xyxyn = torch.tensor(boxes)
        self.conf = torch.tensor(conf)


class _Yolo:
    def __call__(self, image, verbose=False):
        return [type("Result", (), {"boxes": _Boxes([[0.1, 0.2, 0.3, 0.4]], [0.9])})()]


EXPOSED = {"label": "FEMALE_BREAST_EXPOSED", "score": 0.9, "box": [0.1, 0.1, 0.3, 0.3], "source": "nudenet"}
COVERED = {"label": "FEMALE_BREAST_COVERED", "score": 0.9, "box": [0.1, 0.1, 0.3, 0.3], "source": "nudenet"}


def test_rate_images_keeps_raw_evidence_and_yolo_never_decides():
    ensemble = _Ensemble({True: [EXPOSED], False: [COVERED]})
    images = [Image.new("RGB", (8, 8), (255, 0, 0)), Image.new("RGB", (8, 8), (0, 0, 0))]
    results, warnings = content_rating.rate_images(images, "strict", ensemble=ensemble, detectors=[("breast", _Yolo())])
    assert warnings == []
    assert [item["content_rating"] for item in results] == ["nsfw", "sfw"]
    assert {region["source"] for region in results[1]["nsfw_regions"]} == {"nudenet", "yolo"}
    assert results[1]["nsfw_regions"][-1] == {"label": "breast", "score": 0.9, "box": [0.1, 0.2, 0.3, 0.4], "source": "yolo"}
    assert classify(results[1]["nsfw_regions"], **resolve_options("cautious"))["rating"] == "sfw"
    assert content_rating.rate_images(images, "off") == (None, [])


def test_rate_images_reports_missing_models(tmp_path):
    results, warnings = content_rating.rate_images([Image.new("RGB", (8, 8))], "strict", model_dir=str(tmp_path), use_yolo=False)
    assert results is None and "Content rating skipped" in warnings[0]


def test_save_writes_a_rating_per_image(monkeypatch, tmp_path):
    saved = []

    def fake_save(images, prefix, settings, prompt, metadata):
        saved.append(metadata["bubba_metadata"])
        return {"images": [{"filename": f"img_{len(saved)}.png", "subfolder": "", "type": "output"}]}

    def fake_rate(pil_images, mode, model_dir, use_yolo):
        assert mode == "balanced" and use_yolo is False
        return [
            {"content_rating": "nsfw", "nsfw_score": 0.9, "nsfw_regions": [EXPOSED]},
            {"content_rating": "sfw", "nsfw_score": 0.0, "nsfw_regions": []},
        ], []

    monkeypatch.setattr("src.bubba_nodes.compat.core_nodes.save_image_advanced", fake_save)
    monkeypatch.setattr(save_image_module, "rate_images", fake_rate)
    monkeypatch.setattr(save_image_module, "get_output_directory", lambda: tmp_path)
    result = BubbaSaveImage.execute(
        image=torch.zeros(2, 8, 8, 3),
        metadata=BubbaMetadata(seed=5),
        save_prefix="x",
        save_workflow_metadata=False,
        content_rating="balanced",
        nsfw_yolo_boxes=False,
    )
    assert [item["content_rating"] for item in saved] == ["nsfw", "sfw"]
    assert saved[0]["nsfw_regions"][0]["label"] == "FEMALE_BREAST_EXPOSED"
    assert len(result.ui["images"]) == 2


def test_metadata_coerces_rating_fields():
    metadata = BubbaMetadata.coerce({"content_rating": "NSFW", "nsfw_score": 7, "nsfw_regions": [EXPOSED, {"box": [1, 2]}, "junk"]})
    assert (metadata.content_rating, metadata.nsfw_score, len(metadata.nsfw_regions)) == ("nsfw", 1.0, 1)
    assert BubbaMetadata.coerce({"content_rating": "spicy"}).content_rating == ""
