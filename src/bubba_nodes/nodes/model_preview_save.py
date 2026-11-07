from __future__ import annotations

from pathlib import Path
import os
import tempfile

from comfy_api.latest import IO

from ..compat.core_nodes import checkpoint_names, diffusion_model_names
from ..compat.paths import get_full_path_or_raise, get_folder_paths
from ..models import BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.image_ops import tensor_sample_to_pil


_MODEL_FOLDERS = ["checkpoints", "diffusion_models"]
_PREVIEW_EXTENSIONS = ("jpeg", "jpg", "png", "webp")
_NONE_MODEL = "None"


def _preview_candidates(model_path: Path) -> list[Path]:
    stem = model_path.with_suffix("")
    candidates: list[Path] = []
    for ext in _PREVIEW_EXTENSIONS:
        candidates.append(Path(f"{stem}.preview.{ext}"))
    for ext in _PREVIEW_EXTENSIONS:
        candidates.append(Path(f"{stem}.{ext}"))
    return candidates


class BubbaSaveModelPreview(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe = IO.Custom("BUBBA_PIPE")
        return IO.Schema(
            node_id="BubbaSaveModelPreview",
            display_name="Bubba Save Model Preview",
            category="Bubba Nodes/Image/Save",
            description="Saves an image beside a checkpoint or diffusion model as its menu preview image.",
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                IO.Combo.Input("ckpt_name", options=[_NONE_MODEL, *checkpoint_names()], default=_NONE_MODEL),
                IO.Combo.Input("diffusion_model_name", options=[_NONE_MODEL, *diffusion_model_names()], default=_NONE_MODEL),
                IO.Combo.Input("model_folder", options=_MODEL_FOLDERS, default="checkpoints"),
                IO.Boolean.Input("overwrite_current", default=False),
            ],
            outputs=[
                pipe.Output("pipe"),
                IO.String.Output("preview_path"),
                IO.String.Output("info"),
            ],
            is_output_node=True,
        )

    @staticmethod
    def _select_model_name(model_folder: str, ckpt_name: str, diffusion_model_name: str) -> str:
        selected = diffusion_model_name if model_folder == "diffusion_models" else ckpt_name
        selected_name = str(selected or "").strip()
        return "" if selected_name == _NONE_MODEL else selected_name

    @staticmethod
    def _first_image_sample(image):
        try:
            return image[0]
        except Exception as error:
            raise ValueError("Bubba Save Model Preview expected an IMAGE batch with at least one image.") from error

    @classmethod
    def execute(
        cls,
        model_folder="checkpoints",
        ckpt_name="",
        diffusion_model_name="",
        overwrite_current=False,
        pipe=None,
        image=None,
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_image = resolve_pipe_value(image, source_pipe.image, "image")
        if model_folder not in _MODEL_FOLDERS:
            raise ValueError("Unsupported model folder.")
        folder_name = model_folder
        model_name = cls._select_model_name(folder_name, ckpt_name, diffusion_model_name)
        if not model_name:
            raise ValueError("Bubba Save Model Preview needs a selected checkpoint or diffusion model.")

        model_path = Path(get_full_path_or_raise(folder_name, model_name)).resolve()
        roots = [Path(root).resolve() for root in get_folder_paths(folder_name)]
        if not any(model_path.is_relative_to(root) for root in roots) or not model_path.is_file():
            raise ValueError("Model preview path must stay inside a configured model directory.")
        target_path = model_path.with_suffix(".preview.png")
        if target_path.is_symlink():
            raise ValueError("Refusing to overwrite a symlinked model preview.")
        existing_previews = [path for path in _preview_candidates(model_path) if path.exists() and path.is_file()]
        if existing_previews and not overwrite_current:
            existing_text = "\n".join(str(path) for path in existing_previews)
            raise FileExistsError(f"Preview image already exists. Enable overwrite_current to replace it.\n{existing_text}")

        preview_image = tensor_sample_to_pil(cls._first_image_sample(resolved_image)).convert("RGB")
        # Finish encoding before replacing existing previews, including on write failure.
        with tempfile.NamedTemporaryFile(dir=target_path.parent, suffix=".png", delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            preview_image.save(temporary_path, format="PNG")
            if overwrite_current:
                os.replace(temporary_path, target_path)
            else:
                # Exclusive creation prevents a concurrent writer from being overwritten.
                with target_path.open("xb") as output:
                    output.write(temporary_path.read_bytes())
        finally:
            temporary_path.unlink(missing_ok=True)
        if overwrite_current:
            for path in existing_previews:
                if path != target_path:
                    path.unlink()
        updated_pipe = source_pipe.updated(
            image=resolved_image,
            mask=source_pipe.mask if resolved_image is source_pipe.image else None,
            latent=source_pipe.latent if resolved_image is source_pipe.image else None,
        )
        info = f"Saved model preview: {target_path}\nModel folder: {folder_name}\nModel: {model_name}"
        return IO.NodeOutput(updated_pipe, str(target_path), info)
