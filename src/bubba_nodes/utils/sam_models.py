from __future__ import annotations

from pathlib import Path

import numpy as np
import torch

from ..compat.paths import get_folder_paths, get_models_directory

NO_SAM = "None"
_SUFFIXES = {".pth", ".pt"}
_ARCHITECTURES = ("vit_h", "vit_l", "vit_b")


def sam_roots() -> list[Path]:
    roots = [*get_folder_paths("sams"), get_models_directory() / "sams"]
    return list(dict.fromkeys(roots))


def _architecture(filename: str) -> str | None:
    lowered = filename.lower()
    return next((name for name in _ARCHITECTURES if name in lowered), None)


def discover_sam_models() -> list[str]:
    names = {
        path.name
        for root in sam_roots()
        if root.is_dir()
        for path in root.iterdir()
        if path.is_file() and path.suffix.lower() in _SUFFIXES and _architecture(path.name)
    }
    return sorted(names)


def sam_dropdown_values() -> list[str]:
    try:
        return [NO_SAM, *discover_sam_models()]
    except OSError:
        return [NO_SAM]


def resolve_sam_path(model_name: str) -> tuple[str, Path]:
    filename = str(model_name or "")
    architecture = _architecture(filename)
    if Path(filename).name != filename or Path(filename).suffix.lower() not in _SUFFIXES or architecture is None:
        raise ValueError(f"Invalid SAM model '{model_name}'. Expected a Meta checkpoint such as sam_vit_b_01ec64.pth.")
    for root in sam_roots():
        if (root / filename).is_file():
            return architecture, root / filename
    raise FileNotFoundError(f"SAM model '{filename}' was not found in: {', '.join(str(root) for root in sam_roots())}")


def load_sam_predictor(model_name: str):
    architecture, path = resolve_sam_path(model_name)
    try:
        from ultralytics.models.sam import Predictor
        from ultralytics.models.sam import build as sam_build
    except ImportError as error:
        raise RuntimeError("SAM refinement requires ultralytics in the ComfyUI Python environment.") from error
    model = getattr(sam_build, f"build_sam_{architecture}")(str(path))
    predictor = Predictor(overrides=dict(task="segment", mode="predict", imgsz=1024, conf=0.25, save=False, verbose=False))
    predictor.setup_model(model=model, verbose=False)
    return predictor


def segment_boxes(predictor, image_bgr: np.ndarray, boxes: list[tuple[int, int, int, int]]) -> list[torch.Tensor | None]:
    """One SAM mask per box, or None for a box SAM returned nothing for."""
    result = predictor(source=image_bgr, bboxes=[list(box) for box in boxes])[0]
    masks = result.masks.data.detach().cpu().float() if result.masks is not None else []
    return [masks[index] if index < len(masks) else None for index in range(len(boxes))]
