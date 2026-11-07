import hashlib
import json
from pathlib import Path
from typing import Any

from PIL import Image
import torch
from comfy_api.latest import IO

# TODO(new-node): Add a batch directory loader node that emits image, mask, and metadata streams with deterministic ordering.

from ..compat.paths import exists_annotated_filepath, get_annotated_filepath, get_input_directory, input_image_files
from ..compat.runtime import pillow_call
from ..compat.core_nodes import load_image_pixels

from ..models import BubbaMetadata, BubbaPipe
from ..utils.generation_params import parse_a1111_parameters, parse_comfy_prompt


class BubbaLoadImageWithMetadata(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        files = input_image_files()
        if files:
            image_input = IO.Combo.Input("image", options=sorted(files), extra_dict={"image_upload": True})
        else:
            image_input = IO.String.Input("image", default="")
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaLoadImageWithMetadata",
            display_name="Bubba Load Image (With Metadata)",
            category="Bubba Nodes/Image/Load",
            description="Loads image, mask, and embedded Bubba PNG metadata.",
            inputs=[image_input],
            outputs=[
                pipe.Output("pipe"),
                IO.Image.Output("image"),
                IO.Mask.Output("mask"),
                metadata.Output("metadata"),
                IO.String.Output("metadata_text"),
            ],
        )

    @staticmethod
    def _call_pillow(func, *args) -> Any:
        return pillow_call(func, *args)

    @classmethod
    def _resolve_image_path(cls, image: str) -> str:
        raw = str(image or "").strip()
        if not raw:
            raise ValueError("image is required.")

        return get_annotated_filepath(raw)

    @staticmethod
    def _extract_bubba_metadata(image_info: dict) -> tuple[BubbaMetadata, str]:
        raw_json = str(image_info.get("bubba_metadata", "") or "").strip()
        metadata = BubbaMetadata.from_json(raw_json)
        return (metadata, metadata.to_json(pretty=True))

    @staticmethod
    def _extract_foreign_metadata(image_info: dict) -> BubbaMetadata:
        parameters = str(image_info.get("parameters", "") or "").strip()
        if parameters:
            return parse_a1111_parameters(parameters)
        return parse_comfy_prompt(image_info.get("prompt", ""))

    @classmethod
    def execute(cls, image):
        image_path = cls._resolve_image_path(image)
        try:
            pixels, mask = load_image_pixels(image)
            if tuple(mask.shape[-2:]) != tuple(pixels.shape[1:3]) and not torch.any(mask):
                mask = torch.zeros(pixels.shape[:3], device=pixels.device, dtype=pixels.dtype)
            metadata = BubbaMetadata()
            embedded = False
            foreign = BubbaMetadata()
            try:
                with cls._call_pillow(Image.open, image_path) as img:
                    embedded = bool(img.info.get("bubba_metadata"))
                    metadata, _ = cls._extract_bubba_metadata(img.info)
                    if not embedded:
                        foreign = cls._extract_foreign_metadata(img.info)
            except (OSError, ValueError):
                # EXR is decoded by core; Pillow may not recognize the container.
                pass
            sidecar = Path(image_path).with_suffix(".bubba.json")
            if not embedded and sidecar.exists():
                if sidecar.stat().st_size > 1024 * 1024:
                    raise ValueError("Bubba metadata sidecar exceeds 1 MiB.")
                metadata = BubbaMetadata.coerce(json.loads(sidecar.read_text(encoding="utf-8")))
            elif not embedded:
                metadata = foreign
            pipe = BubbaPipe(image=pixels, mask=mask, metadata=metadata)
            return IO.NodeOutput(pipe, pixels, mask, metadata, metadata.to_json(pretty=True))
        except ValueError:
            raise
        except Exception as error:
            raise ValueError(f"Bubba Load Image could not read image '{image}': {error}") from error

    @classmethod
    def fingerprint_inputs(cls, image):
        image_path = cls._resolve_image_path(image)
        digest = hashlib.sha256()
        with open(image_path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        sidecar = Path(image_path).with_suffix(".bubba.json")
        if sidecar.exists():
            if sidecar.stat().st_size > 1024 * 1024:
                raise ValueError("Bubba metadata sidecar exceeds 1 MiB.")
            digest.update(sidecar.read_bytes())
        return digest.digest().hex()

    @classmethod
    def validate_inputs(cls, image):
        raw = str(image or "").strip()
        if not raw:
            return "Invalid image file: empty path"

        input_dir = get_input_directory()
        if input_dir.exists():
            if not exists_annotated_filepath(raw):
                return f"Invalid image file: {raw}"
            return True

        try:
            path = cls._resolve_image_path(raw)
            with open(path, "rb"):
                pass
        except Exception:
            return f"Invalid image file: {raw}"
        return True
