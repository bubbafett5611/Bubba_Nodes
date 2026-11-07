from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from ..compat.checkpoint_io import load_state_dict_guess_config, load_torch_file, save_torch_file
from ..compat.paths import get_filename_list, get_folder_paths, get_full_path_or_raise
from .checkpointing import checkpoint_display_name, checkpoint_sha256, checkpoint_short_hash


_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-/]+")


def checkpoint_choices() -> list[str]:
    return get_filename_list("checkpoints")


def checkpoint_path(ckpt_name: str) -> Path:
    return Path(get_full_path_or_raise("checkpoints", ckpt_name))


def checkpoint_root() -> Path:
    paths = get_folder_paths("checkpoints")
    if not paths:
        raise RuntimeError("No ComfyUI checkpoint folder is configured.")
    return Path(paths[0])


def sanitize_checkpoint_prefix(value: str, fallback: str = "bubba_merge") -> str:
    text = str(value or "").replace("\\", "/").strip().strip("/")
    text = _SAFE_FILENAME_RE.sub("_", text)
    text = re.sub(r"_+", "_", text).strip("._-/")
    return text or fallback


def ensure_safetensors_name(value: str) -> str:
    text = sanitize_checkpoint_prefix(value)
    if text.lower().endswith((".safetensors", ".sft")):
        return text
    if "." in Path(text).name:
        text = str(Path(text).with_suffix(""))
    return f"{text}.safetensors"


def resolve_checkpoint_save_path(filename_prefix: str, overwrite: bool) -> tuple[Path, str]:
    relative_name = ensure_safetensors_name(filename_prefix)
    root = checkpoint_root().resolve()
    target = (root / relative_name).resolve()
    if root not in target.parents and target != root:
        raise ValueError("Checkpoint save path must stay inside the ComfyUI checkpoints folder.")
    target.parent.mkdir(parents=True, exist_ok=True)

    if overwrite or not target.exists():
        return target, str(target.relative_to(root)).replace("\\", "/")

    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    for index in range(1, 10000):
        candidate = parent / f"{stem}_{index:03d}{suffix}"
        if not candidate.exists():
            return candidate, str(candidate.relative_to(root)).replace("\\", "/")
    raise FileExistsError(f"Could not find available filename for {relative_name!r}.")


def load_checkpoint_state_dict(ckpt_name: str) -> tuple[dict[str, Any], dict[str, str]]:
    path = checkpoint_path(ckpt_name)
    state_dict, metadata = load_torch_file(str(path))
    if not isinstance(state_dict, dict):
        raise ValueError(f"Checkpoint {ckpt_name!r} did not load as a state dict.")
    return state_dict, {str(k): str(v) for k, v in dict(metadata or {}).items()}


def load_merged_checkpoint_objects(state_dict: dict[str, Any], metadata: dict[str, str] | None = None):
    # Comfy's checkpoint loading path mutates the state dict while it builds the
    # live MODEL/CLIP/VAE objects. Keep the merge payload intact so it can still
    # be saved afterward.
    model, clip, vae, _clipvision = load_state_dict_guess_config(state_dict, metadata)
    return model, clip, vae


def blend_tensors(left: Any, right: Any, ratio: float) -> Any:
    import torch

    output_dtype = left.dtype
    left_float = left.detach().to(device="cpu", dtype=torch.float32)
    right_float = right.detach().to(device="cpu", dtype=torch.float32)
    merged = left_float.mul(1.0 - ratio).add(right_float, alpha=ratio)
    return merged.to(dtype=output_dtype).contiguous()


def diff_add_tensors(base: Any, add: Any, subtract: Any, strength: float) -> Any:
    import torch

    output_dtype = base.dtype
    base_float = base.detach().to(device="cpu", dtype=torch.float32)
    add_float = add.detach().to(device="cpu", dtype=torch.float32)
    subtract_float = subtract.detach().to(device="cpu", dtype=torch.float32)
    merged = base_float.add(add_float.sub(subtract_float), alpha=strength)
    return merged.to(dtype=output_dtype).contiguous()


def validate_merge_metadata(*metadata):
    """Reject configuration differences that cannot be inferred from tensor shapes."""
    keys = {
        key for item in metadata for key in item if any(token in key.lower() for token in ("config", "architecture", "attention", "quant"))
    }
    for key in keys:
        if "quant" in key.lower():
            raise ValueError(f"Quantized checkpoint merging is unsupported ({key}); use floating-point source checkpoints.")
        values = []
        for item in metadata:
            value = item.get(key)
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    pass
            values.append(value)
        if any(value != values[0] for value in values[1:]):
            raise ValueError(f"Checkpoint architecture or attention configuration differs: {key}")


def validate_merge_inputs(*states):
    """Only matching ordinary floating-point layouts are safe to interpolate."""
    import torch

    reference = states[0]
    for state in states:
        if set(state) != set(reference):
            raise ValueError("Checkpoint key sets differ; merging different model layouts is unsupported.")
        for key, value in state.items():
            lowered = key.lower()
            if any(
                token in lowered
                for token in (
                    "comfy_quant",
                    "quantization",
                    "quant_state",
                    "qweight",
                    "qzeros",
                    "weight_scale",
                    "input_scale",
                    "scale_weight",
                    "scale_input",
                    "comfy_attention",
                    "packed",
                )
            ):
                raise ValueError(f"Unsupported quantized/configured merge tensor: {key}")
            if not isinstance(value, torch.Tensor) or not isinstance(reference[key], torch.Tensor):
                raise ValueError(f"Unsupported non-tensor checkpoint entry: {key}")
            if value.shape != reference[key].shape:
                raise ValueError(f"Checkpoint tensor shapes differ: {key}")
            if key == "model_ema.num_updates" and value.numel() == 1:
                # Training counter, not a model weight; fp16 exports can store nonfinite values.
                if value.dtype != reference[key].dtype or not torch.equal(
                    value.cpu().reshape(-1).view(torch.uint8), reference[key].cpu().reshape(-1).view(torch.uint8)
                ):
                    raise ValueError("Checkpoint EMA training counters differ; cannot preserve them unchanged.")
                continue
            if value.dtype not in (torch.float16, torch.bfloat16, torch.float32, torch.float64):
                if not key.endswith("position_ids") or not torch.equal(value.cpu(), reference[key].cpu()):
                    raise ValueError(f"Unsupported packed or differing non-floating tensor: {key}")
            elif not torch.isfinite(value).all():
                raise ValueError(f"Nonfinite checkpoint tensor: {key}")


def _is_blended(key: str, value: Any) -> bool:
    # Validation guarantees identical keys and shapes; the EMA counter and the integer
    # tensors validation allows (equal position_ids) are copied from A unchanged.
    return key != "model_ema.num_updates" and value.is_floating_point()


def _merge_stats(merged: dict[str, Any], sd_a: dict[str, Any]) -> dict[str, int]:
    blended = sum(1 for key, value in sd_a.items() if _is_blended(key, value))
    return {"merged_tensors": blended, "copied_tensors": len(merged) - blended}


def binary_merge_state_dict(sd_a: dict[str, Any], sd_b: dict[str, Any], ratio: float) -> tuple[dict[str, Any], dict[str, int]]:
    validate_merge_inputs(sd_a, sd_b)
    merged = {key: blend_tensors(value_a, sd_b[key], ratio) if _is_blended(key, value_a) else value_a for key, value_a in sd_a.items()}
    return merged, _merge_stats(merged, sd_a)


def triple_merge_state_dict(
    sd_a: dict[str, Any],
    sd_b: dict[str, Any],
    sd_c: dict[str, Any],
    strength: float,
) -> tuple[dict[str, Any], dict[str, int]]:
    validate_merge_inputs(sd_a, sd_b, sd_c)
    merged = {
        key: diff_add_tensors(value_a, sd_b[key], sd_c[key], strength) if _is_blended(key, value_a) else value_a
        for key, value_a in sd_a.items()
    }
    return merged, _merge_stats(merged, sd_a)


def recipe_metadata(recipe: dict[str, Any]) -> dict[str, str]:
    return {
        "bubba_merge_recipe": json.dumps(recipe, ensure_ascii=False, sort_keys=True),
        "bubba_merge_created_at": datetime.now().isoformat(timespec="seconds"),
    }


def recipe_text(recipe: dict[str, Any], pretty: bool = True) -> str:
    return json.dumps(recipe, ensure_ascii=False, indent=2 if pretty else None, sort_keys=True)


def checkpoint_fingerprint(ckpt_name: str) -> dict[str, Any]:
    path = checkpoint_path(ckpt_name)
    stat = path.stat()
    return {
        "checkpoint_name": str(ckpt_name),
        "display_name": checkpoint_display_name(ckpt_name),
        "path": str(path),
        "sha256": checkpoint_sha256(path),
        "short_hash": checkpoint_short_hash(path),
        "file_size_bytes": stat.st_size,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
    }


def save_checkpoint_merge(state_dict: dict[str, Any], filename_prefix: str, metadata: dict[str, str], overwrite: bool) -> tuple[Path, str]:
    validate_merge_inputs(state_dict)
    validate_merge_metadata(metadata)
    if not state_dict:
        raise ValueError("Refusing to save an empty checkpoint merge payload. Re-run the merge node with the updated Bubba Nodes code.")

    target, relative_name = resolve_checkpoint_save_path(filename_prefix, overwrite=overwrite)
    save_torch_file(state_dict, str(target), metadata)
    return target, relative_name
