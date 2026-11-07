from __future__ import annotations

from pathlib import Path

from comfy_api.latest import IO

from ..compat.paths import get_input_directory
from .load_image_with_metadata import BubbaLoadImageWithMetadata

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_SORTS = ["name", "newest", "oldest"]


def list_folder_images(folder: str, sort: str) -> tuple[Path, list[Path]]:
    root = get_input_directory().resolve()
    target = (root / folder.strip().strip("/\\")).resolve()
    if target != root and root not in target.parents:
        raise ValueError("Folder must be inside the ComfyUI input directory.")
    if not target.is_dir():
        raise ValueError(f"Input folder not found: {folder or '.'}")
    files = [path for path in target.iterdir() if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES]
    if not files:
        raise ValueError(f"No images in input folder: {folder or '.'}")
    if sort == "name":
        files.sort(key=lambda path: path.name.lower())
    else:
        files.sort(key=lambda path: path.stat().st_mtime, reverse=sort == "newest")
    return root, files


class BubbaLoadImageFolder(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaLoadImageFolder",
            display_name="Bubba Load Image Folder",
            category="Bubba Nodes/Image/Load",
            description="Loads one image per run from an input subfolder, wrapping around. Set the index to increment after each run to step through the folder.",
            inputs=[
                IO.String.Input("folder", default="", tooltip="Subfolder of the ComfyUI input directory."),
                IO.Int.Input("index", default=0, min=0, max=0xFFFFFFFF, control_after_generate=True),
                IO.Combo.Input("sort", options=_SORTS),
            ],
            outputs=[
                pipe.Output("pipe"),
                IO.Image.Output("image"),
                IO.Mask.Output("mask"),
                metadata.Output("metadata"),
                IO.String.Output("filename"),
                IO.String.Output("info"),
            ],
        )

    @classmethod
    def execute(cls, folder, index, sort):
        root, files = list_folder_images(folder, sort)
        chosen = files[index % len(files)]
        pipe, image, mask, metadata, _ = BubbaLoadImageWithMetadata.execute(chosen.relative_to(root).as_posix()).result
        return IO.NodeOutput(pipe, image, mask, metadata, chosen.name, f"{index % len(files) + 1}/{len(files)}: {chosen.name}")

    @classmethod
    def fingerprint_inputs(cls, folder, index, sort):
        root, files = list_folder_images(folder, sort)
        chosen = files[index % len(files)]
        return f"{chosen}:{chosen.stat().st_mtime_ns}:{len(files)}"
