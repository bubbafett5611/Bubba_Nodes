import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping
import torch

from comfy_api.latest import IO, UI

from ..compat.paths import get_full_path_or_raise, get_output_directory, get_temp_directory
from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.checkpointing import checkpoint_display_name, checkpoint_short_hash
from ..utils.content_rating import RATING_MODES, rate_images
from ..utils.image_ops import tensor_sample_to_pil
from ..utils.paths import DEFAULT_SAVE_PREFIX, sanitize_relative_save_prefix

FOLDER_LAYOUTS = ["date", "save_prefix"]
_DEFAULT_METADATA_DICT = BubbaMetadata().to_dict()


def dated_save_prefix(save_prefix: str, now: datetime | None = None) -> str:
    """Return YYYY-MM/DD/<last component of save_prefix>."""
    moment = now or datetime.now()
    name = save_prefix.rsplit("/", 1)[-1]
    return f"{moment:%Y-%m}/{moment:%d}/{name}"


_METADATA_FIELDS_IGNORED_FOR_EMPTY_WARNING = {"save_prefix"}


class BubbaSaveImage(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaSaveImage",
            display_name="Bubba Save Image",
            category="Bubba Nodes/Image/Save",
            description=(
                "Saves images with workflow, A1111, and Bubba PNG metadata options. content_rating runs the NudeNet + WD "
                "tagger ensemble per image (YOLO breast/nipple boxes only locate) and stores the rating and regions in "
                "Bubba metadata for Bubba Media Viewer."
            ),
            inputs=[
                pipe.Input("pipe", optional=True),
                IO.Image.Input("image", optional=True),
                metadata.Input("metadata", optional=True),
                IO.String.Input("save_prefix", default=""),
                IO.Combo.Input("file_format", options=["png", "exr", "avif"], default="png"),
                IO.Combo.Input(
                    "bit_depth",
                    options=["8-bit", "16-bit", "16-bit float", "32-bit float", "8-bit YUV420", "10-bit YUV420"],
                    default="8-bit",
                ),
                IO.Combo.Input(
                    "content_rating",
                    options=RATING_MODES,
                    default="strict",
                    tooltip="Rate each saved image for NSFW content (off skips the models). Strict = nudity only.",
                ),
                IO.Boolean.Input("preview_only", default=False),
                IO.Boolean.Input("save_workflow_metadata", default=True),
                IO.Boolean.Input("save_a1111_metadata", default=False),
                IO.Boolean.Input(
                    "nsfw_yolo_boxes",
                    default=True,
                    tooltip="Add breastboxAdetailer / nipples YOLO boxes as blur locations (they never decide the rating).",
                ),
                IO.Combo.Input("color_space", options=["sRGB", "linear", "HDR", "HDR PQ"], default="sRGB"),
                IO.String.Input(
                    "nsfw_model_dir",
                    default="",
                    tooltip="Folder with 640m.onnx and wd-vit-tagger-v3.onnx. Empty = %APPDATA%/Bubba Media Viewer/models/nsfw (shared with the viewer).",
                ),
                # Appended last: saved workflows store widget values by position.
                IO.Combo.Input(
                    "folder_layout",
                    options=FOLDER_LAYOUTS,
                    default="date",
                    tooltip=(
                        "date = save to YYYY-MM/DD/<name>, using only the last part of save_prefix as the file name. "
                        "save_prefix = use save_prefix's folders as typed."
                    ),
                ),
            ],
            outputs=[pipe.Output("pipe"), metadata.Output("metadata"), IO.String.Output("saved_paths"), IO.String.Output("info")],
            hidden=[IO.Hidden.prompt, IO.Hidden.extra_pnginfo],
            is_output_node=True,
        )

    @staticmethod
    def _is_default_metadata(metadata: BubbaMetadata) -> bool:
        return metadata.to_dict() == _DEFAULT_METADATA_DICT

    @staticmethod
    def _has_generation_metadata(metadata: BubbaMetadata) -> bool:
        metadata_dict = metadata.to_dict()
        return any(
            metadata_dict.get(key) != default_value
            for key, default_value in _DEFAULT_METADATA_DICT.items()
            if key not in _METADATA_FIELDS_IGNORED_FOR_EMPTY_WARNING
        )

    @classmethod
    def _metadata_input_warnings(cls, metadata_was_connected: bool, metadata: BubbaMetadata) -> list[str]:
        if not metadata_was_connected or cls._has_generation_metadata(metadata):
            return []
        return ["Bubba metadata input is connected but contains no model, prompt, sampler, seed, or LoRA data."]

    @staticmethod
    def _is_sweep_cell_batch(metadata: BubbaMetadata, images: torch.Tensor) -> bool:
        """An XY sweep's cells batch: one image per grid cell, not yet numbered."""
        if not metadata.sweep_id or metadata.sweep_index != -1 or not metadata.sweep_x_labels:
            return False
        cell_count = len(metadata.sweep_x_labels) * max(1, len(metadata.sweep_y_labels))
        return cell_count > 1 and images.shape[0] == cell_count

    @staticmethod
    def _resolve_base_dir(image_type: str) -> Path:
        if image_type == "temp":
            return get_temp_directory()
        return get_output_directory()

    @classmethod
    def _resolve_saved_image_path(cls, item: dict) -> Path | None:
        filename = str(item.get("filename", "")).strip()
        if not filename:
            return None
        subfolder = str(item.get("subfolder", "")).strip()
        image_type = str(item.get("type", "output")).strip() or "output"
        base_dir = cls._resolve_base_dir(image_type)
        return (base_dir / subfolder / filename).resolve()

    @staticmethod
    def _serialize_png_text_value(value: Any) -> str | None:
        if isinstance(value, str):
            return value
        try:
            return json.dumps(value)
        except Exception:
            return None

    @classmethod
    def _build_png_text_entries(
        cls,
        metadata_json: str | None,
        save_workflow_metadata: bool,
        save_a1111_metadata: bool,
        metadata: BubbaMetadata,
        prompt: Any,
        extra_pnginfo: Mapping[str, Any] | None,
    ) -> dict[str, str]:
        entries: dict[str, str] = {}
        if save_workflow_metadata:
            prompt_text = cls._serialize_png_text_value(prompt)
            if prompt_text is not None:
                entries["prompt"] = prompt_text
            if isinstance(extra_pnginfo, Mapping):
                for key, value in extra_pnginfo.items():
                    text_value = cls._serialize_png_text_value(value)
                    if text_value is not None:
                        entries[str(key)] = text_value
        if metadata_json:
            entries["bubba_metadata"] = metadata_json
        if save_a1111_metadata:
            parameters_text = cls._build_a1111_parameters(metadata, prompt)
            if parameters_text:
                entries["parameters"] = parameters_text
        return entries

    @staticmethod
    def _format_a1111_sampler(metadata: BubbaMetadata) -> str:
        sampler = metadata.sampler_name.strip()
        scheduler = metadata.scheduler.strip()
        if not sampler:
            return ""
        if scheduler and scheduler.lower() not in {"normal", "simple"}:
            return f"{sampler}_{scheduler}"
        return sampler

    @classmethod
    def _find_checkpoint_name_in_prompt(cls, prompt: Any, model_name: str = "") -> str:
        """Return the prompt's checkpoint matching model_name, or the first one when no model is recorded."""
        if not isinstance(prompt, Mapping):
            return ""
        for node in prompt.values():
            if not isinstance(node, Mapping):
                continue
            inputs = node.get("inputs")
            if not isinstance(inputs, Mapping):
                continue
            ckpt_name = str(inputs.get("ckpt_name", "") or "").strip()
            # A hash from a different checkpoint in the graph would mislabel the image.
            if ckpt_name and (not model_name or checkpoint_display_name(ckpt_name) == model_name):
                return ckpt_name
        return ""

    @classmethod
    def _resolve_a1111_model_fields(cls, metadata: BubbaMetadata, prompt: Any) -> tuple[str, str]:
        checkpoint_name = cls._find_checkpoint_name_in_prompt(prompt, metadata.model_name)
        model_name = metadata.model_name or checkpoint_display_name(checkpoint_name)
        model_hash = ""
        if checkpoint_name:
            try:
                checkpoint_path = get_full_path_or_raise("checkpoints", checkpoint_name)
                model_hash = checkpoint_short_hash(checkpoint_path)
            except Exception:
                model_hash = ""
        return model_name, model_hash

    @classmethod
    def _build_a1111_parameters(cls, metadata: BubbaMetadata, prompt: Any) -> str:
        if not cls._has_generation_metadata(metadata):
            return ""

        lines = [metadata.positive_prompt]
        if metadata.negative_prompt:
            lines.append(f"Negative prompt: {metadata.negative_prompt}")

        fields: list[str] = []
        if metadata.steps > 0:
            fields.append(f"Steps: {metadata.steps}")
        sampler = cls._format_a1111_sampler(metadata)
        if sampler:
            fields.append(f"Sampler: {sampler}")
        if metadata.cfg > 0:
            fields.append(f"CFG scale: {metadata.cfg:g}")
        if metadata.seed > 0:
            fields.append(f"Seed: {metadata.seed}")
        model_name, model_hash = cls._resolve_a1111_model_fields(metadata, prompt)
        if model_hash:
            fields.append(f"Model hash: {model_hash}")
        if model_name:
            fields.append(f"Model: {model_name}")
        if metadata.width > 0 and metadata.height > 0:
            fields.append(f"Size: {metadata.width}x{metadata.height}")
        if metadata.vae_name:
            fields.append(f"VAE: {metadata.vae_name}")
        if metadata.clip_skip > 0:
            fields.append(f"Clip skip: {metadata.clip_skip}")
        if metadata.loras:
            fields.append(f"Lora hashes: \"{', '.join(f'{n}: {s[0]:g}' for n, s in zip(metadata.loras, metadata.lora_strengths))}\"")

        if fields:
            lines.append(", ".join(fields))
        return "\n".join(lines).strip()

    @classmethod
    def _saved_paths_text(cls, save_result: dict) -> str:
        paths: list[str] = []
        for item in save_result.get("images", []):
            if not isinstance(item, dict):
                continue
            path = cls._resolve_saved_image_path(item)
            if path is not None:
                paths.append(str(path))
        return "\n".join(paths)

    @staticmethod
    def _format_info(preview_only: bool, saved_paths: str, warnings: list[str]) -> str:
        lines: list[str] = []
        if preview_only:
            lines.append("Preview only; no output files were saved.")
        elif saved_paths:
            lines.append(f"Saved {len(saved_paths.splitlines())} image(s).")
        else:
            lines.append("No saved image paths were reported by ComfyUI.")
        if warnings:
            lines.extend(warnings)
        return "\n".join(lines)

    @classmethod
    def execute(
        cls,
        save_prefix="",
        preview_only=False,
        save_workflow_metadata=True,
        save_a1111_metadata=False,
        pipe=None,
        image=None,
        metadata=None,
        prompt=None,
        extra_pnginfo=None,
        file_format="png",
        bit_depth="8-bit",
        color_space="sRGB",
        content_rating="off",
        nsfw_yolo_boxes=True,
        nsfw_model_dir="",
        folder_layout="date",
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_images = resolve_pipe_value(image, source_pipe.image, "image")
        if (
            not isinstance(resolved_images, torch.Tensor)
            or not resolved_images.is_floating_point()
            or resolved_images.ndim != 4
            or resolved_images.shape[-1] not in (1, 3, 4)
            or any(size == 0 for size in resolved_images.shape)
            or not torch.isfinite(resolved_images).all()
        ):
            raise ValueError("Saving requires a nonempty finite floating-point IMAGE batch with 1, 3, or 4 channels.")
        if preview_only or file_format != "exr":
            if torch.any(resolved_images < 0) or torch.any(resolved_images > 1):
                raise ValueError("PNG, AVIF, and previews require pixels in [0, 1]; explicitly convert extended-range HDR first.")
        if resolved_images.shape[-1] == 4 and (torch.any(resolved_images[..., 3] < 0) or torch.any(resolved_images[..., 3] > 1)):
            raise ValueError("Straight alpha must be in [0, 1].")
        if file_format == "avif" and resolved_images.shape[-1] == 4:
            raise ValueError("Core AVIF encoding does not support alpha; use PNG or EXR for RGBA images.")
        if file_format == "exr" and bit_depth == "16-bit float" and torch.any(resolved_images.abs() > 65504):
            raise ValueError("Pixels exceed EXR half-float range; select 32-bit float.")
        input_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        metadata_warnings = cls._metadata_input_warnings(metadata is not None, input_metadata)
        normalized_metadata = input_metadata
        raw_save_prefix = (save_prefix or "").strip() or normalized_metadata.save_prefix or DEFAULT_SAVE_PREFIX
        resolved_save_prefix = sanitize_relative_save_prefix(raw_save_prefix)
        if folder_layout == "date" and not preview_only:
            resolved_save_prefix = dated_save_prefix(resolved_save_prefix)
        normalized_metadata = normalized_metadata.updated(save_prefix=resolved_save_prefix)
        updated_pipe = source_pipe.updated(image=resolved_images, metadata=normalized_metadata)
        has_metadata = not cls._is_default_metadata(normalized_metadata)
        metadata_json_pretty = normalized_metadata.to_json(pretty=True) if has_metadata else None

        if preview_only:
            result = UI.PreviewImage(resolved_images, cls=cls).as_dict()
            if metadata_warnings:
                result["metadata_warnings"] = metadata_warnings
            if metadata_json_pretty is not None:
                result["metadata_text"] = metadata_json_pretty
            saved_paths = ""
            info = cls._format_info(True, saved_paths, metadata_warnings)
            return IO.NodeOutput(updated_pipe, normalized_metadata, saved_paths, info, ui=result)

        from ..compat.core_nodes import save_image_advanced

        valid_depths = {"png": {"8-bit", "16-bit"}, "exr": {"16-bit float", "32-bit float"}, "avif": {"8-bit YUV420", "10-bit YUV420"}}
        valid_spaces = {"png": {"sRGB"}, "exr": {"sRGB", "HDR", "linear"}, "avif": {"sRGB", "HDR", "HDR PQ"}}
        if file_format not in valid_depths or bit_depth not in valid_depths[file_format] or color_space not in valid_spaces[file_format]:
            raise ValueError("Unsupported image format, bit depth, or color-space combination.")
        hidden = getattr(cls, "hidden", None)
        if prompt is None:
            prompt = getattr(hidden, "prompt", None)
        if extra_pnginfo is None:
            extra_pnginfo = getattr(hidden, "extra_pnginfo", None)
        settings = {"format": file_format, "bit_depth": bit_depth, "input_color_space": color_space}
        if file_format == "avif":
            settings.update(crf=18, save_mode={"save_mode": "separate"})

        def save_batch(images, batch_metadata: BubbaMetadata) -> dict:
            batch_json = None if cls._is_default_metadata(batch_metadata) else batch_metadata.to_json(pretty=False)
            png_text_entries = cls._build_png_text_entries(
                batch_json,
                save_workflow_metadata,
                save_a1111_metadata,
                batch_metadata,
                prompt,
                extra_pnginfo,
            )
            final_metadata = dict(extra_pnginfo or {}) if save_workflow_metadata else {}
            final_metadata.pop("prompt", None)
            final_metadata.update({key: value for key, value in png_text_entries.items() if key != "prompt"})
            # Core serializes extra values as JSON; pass structured values once.
            for key in tuple(final_metadata):
                if key != "parameters" and isinstance(final_metadata[key], str):
                    try:
                        final_metadata[key] = json.loads(final_metadata[key])
                    except (ValueError, TypeError):
                        pass
            batch_result = save_image_advanced(
                images, resolved_save_prefix, settings, prompt if save_workflow_metadata else None, final_metadata
            )
            if file_format != "png":
                from ..compat.runtime import metadata_enabled

                if metadata_enabled():
                    for item in batch_result.get("images", []):
                        path = cls._resolve_saved_image_path(item)
                        if path is not None:
                            sidecar = path.with_suffix(".bubba.json")
                            # Exclusive creation avoids overwriting an unrelated artifact.
                            with sidecar.open("x", encoding="utf-8") as handle:
                                handle.write(batch_metadata.to_json(pretty=True))
            return batch_result

        per_image: list[dict] = [{} for _ in range(resolved_images.shape[0])]
        if cls._is_sweep_cell_batch(normalized_metadata, resolved_images):
            # Each XY sweep cell records its grid position so viewers can rebuild the labelled grid.
            for index, fields in enumerate(per_image):
                fields["sweep_index"] = index
        if file_format == "png" and content_rating != "off":
            ratings, rating_warnings = rate_images(
                [tensor_sample_to_pil(sample) for sample in resolved_images],
                content_rating,
                nsfw_model_dir,
                bool(nsfw_yolo_boxes),
            )
            metadata_warnings = metadata_warnings + rating_warnings
            for fields, rating in zip(per_image, ratings or []):
                fields.update(rating)

        if any(per_image):
            result = {}
            for index, fields in enumerate(per_image):
                saved = save_batch(resolved_images[index : index + 1], normalized_metadata.updated(**fields))
                for key, value in saved.items():
                    if isinstance(value, list):
                        result.setdefault(key, []).extend(value)
                    else:
                        result.setdefault(key, value)
        else:
            result = save_batch(resolved_images, normalized_metadata)
        if metadata_warnings:
            result["metadata_warnings"] = metadata_warnings
        if metadata_json_pretty is not None:
            result["metadata_text"] = metadata_json_pretty
        saved_paths = cls._saved_paths_text(result)
        info = cls._format_info(False, saved_paths, metadata_warnings)
        return IO.NodeOutput(updated_pipe, normalized_metadata, saved_paths, info, ui=result)
