"""Save-time content rating for BubbaSaveImage: NudeNet + WD tagger ensemble, YOLO boxes as location evidence.

The ensemble lives in nsfw_detect.py (shared verbatim with Bubba Media Viewer). Results are written into Bubba
metadata as content_rating / nsfw_score / nsfw_regions; the viewer re-judges the stored regions with its own
sensitivity, so the raw evidence (not just the verdict) is kept.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from .nsfw_detect import Ensemble, classify, default_model_dir, resolve_options

RATING_MODES = ["off", "cautious", "balanced", "strict"]
# Location-only YOLO models. They fire on clothed bodies too, so they never decide the rating.
YOLO_LOCATION_MODELS = {"bbox/breastboxAdetailer_v32.pt": "breast", "bbox/nipples_yolov8s.pt": "nipple"}
YOLO_MIN_CONFIDENCE = 0.3

_ensembles: dict[str, Ensemble] = {}
_lock = threading.Lock()


def _ensemble(model_dir: Path) -> Ensemble:
    key = str(model_dir)
    with _lock:
        if key not in _ensembles:
            _ensembles[key] = Ensemble(model_dir)
        return _ensembles[key]


def yolo_regions(image, detectors: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    regions = []
    for label, detector in detectors:
        result = detector(image, verbose=False)[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue
        for box, confidence in zip(boxes.xyxyn.tolist(), boxes.conf.tolist()):
            if confidence >= YOLO_MIN_CONFIDENCE:
                normalised = [round(min(1.0, max(0.0, float(value))), 4) for value in box]
                regions.append({"label": label, "score": round(float(confidence), 4), "box": normalised, "source": "yolo"})
    return regions


def _yolo_detectors() -> tuple[list[tuple[str, Any]], list[str]]:
    from .detailer_models import load_detector

    detectors, missing = [], []
    for name, label in YOLO_LOCATION_MODELS.items():
        try:
            detectors.append((label, load_detector(name)[2]))
        except Exception:
            missing.append(name)
    return detectors, missing


def rate_images(
    pil_images: list, mode: str, model_dir: str = "", use_yolo: bool = True, ensemble=None, detectors=None
) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """Per-image {content_rating, nsfw_score, nsfw_regions}, or (None, warnings) when rating is unavailable."""
    if mode not in RATING_MODES or mode == "off":
        return None, []
    warnings: list[str] = []
    if ensemble is None:
        directory = Path(model_dir).expanduser() if str(model_dir or "").strip() else default_model_dir()
        try:
            ensemble = _ensemble(directory)
        except Exception as error:
            return None, [f"Content rating skipped: {error}"]
    if detectors is None:
        detectors, missing = _yolo_detectors() if use_yolo else ([], [])
        if missing:
            warnings.append(f"YOLO location models not found (skipped): {', '.join(missing)}")
    options = resolve_options(mode)
    results = []
    for image in pil_images:
        regions = ensemble.analyze(image) + yolo_regions(image, detectors)
        verdict = classify(regions, **options)
        results.append({"content_rating": verdict["rating"], "nsfw_score": verdict["score"], "nsfw_regions": regions})
    return results, warnings
