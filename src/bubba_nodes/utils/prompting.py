import re

import torch

# TODO(new-feature): Support weighted tags syntax helpers (e.g., (tag:1.2)) with optional normalization rules.
# TODO(optimize): Memoize prompt section normalization for repeated identical section payloads.


_SPLIT_RE = re.compile(r"\s*,\s*")
_MULTI_SPACE_RE = re.compile(r"\s+")

SECTION_KEYS: tuple[str, ...] = (
    "character",
    "appearance",
    "body",
    "clothing",
    "pose",
    "expression",
    "scene",
    "style",
    "quality",
    "negative",
    "format_mode",
)

POSITIVE_SECTION_KEYS: tuple[str, ...] = (
    "character",
    "appearance",
    "body",
    "clothing",
    "pose",
    "expression",
    "scene",
    "style",
    "quality",
)


def default_prompt_sections() -> dict[str, str]:
    return {
        "character": "",
        "appearance": "",
        "body": "",
        "clothing": "",
        "pose": "",
        "expression": "",
        "scene": "",
        "style": "",
        "quality": "",
        "negative": "",
        "format_mode": "hybrid",
    }


def assemble_prompt_sections(
    appearance: str,
    body: str,
    clothing: str,
    pose: str,
    expression: str,
    scene: str,
    style_tags: str,
    quality_tags: str,
    negative_tags: str,
    format_mode: str,
    character: str = "",
) -> dict[str, str]:
    return {
        "character": character,
        "appearance": appearance,
        "body": body,
        "clothing": clothing,
        "pose": pose,
        "expression": expression,
        "scene": scene,
        "style": style_tags,
        "quality": quality_tags,
        "negative": negative_tags,
        "format_mode": format_mode,
    }


def clean_prompt_value(text: str) -> str:
    value = (text or "").replace("\n", " ").strip(" ,")
    value = _MULTI_SPACE_RE.sub(" ", value)
    return value.strip()


def split_prompt_tokens(text: str) -> list[str]:
    raw = (text or "").replace("\n", ",")
    return [part.strip() for part in _SPLIT_RE.split(raw) if part.strip()]


def dedupe_prompt_tokens(items: list[str]) -> list[str]:
    seen = set()
    output: list[str] = []
    for item in items:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def normalize_prompt_section_value(text: str, cleanup: bool) -> str:
    value = str(text or "").strip()
    if cleanup:
        return clean_prompt_value(value)
    return value


def prompt_value_to_tokens(text: str, cleanup: bool, dedupe: bool) -> list[str]:
    value = normalize_prompt_section_value(text, cleanup)
    tokens = split_prompt_tokens(value)
    if cleanup:
        tokens = [clean_prompt_value(item) for item in tokens]
        tokens = [item for item in tokens if item]
    if dedupe:
        tokens = dedupe_prompt_tokens(tokens)
    return tokens


def format_positive_prompt(values: list[str], format_mode: str) -> str:
    if not values:
        return ""
    if format_mode == "prose":
        if len(values) == 1:
            return values[0]
        return f"{', '.join(values[:-1])}, and {values[-1]}"
    if format_mode == "booru":
        return ", ".join(values)

    if len(values) <= 3:
        return ", ".join(values)
    head = ", ".join(values[:3])
    tail = ", ".join(values[3:])
    return f"{head} | {tail}"


def build_prompts_from_sections(
    sections: dict[str, str],
    cleanup: bool,
    dedupe: bool,
    include_character_in_positive: bool = True,
) -> tuple[str, str, str]:
    # TODO(optimize): Reduce intermediate string joins by building token arrays once and formatting at the end.
    normalized = default_prompt_sections()
    normalized.update(sections)

    format_mode = normalized.get("format_mode", "hybrid")
    if format_mode not in ("booru", "prose", "hybrid"):
        format_mode = "hybrid"
        normalized["format_mode"] = format_mode

    positive_tokens: list[str] = []
    section_lines: list[str] = []

    for key in POSITIVE_SECTION_KEYS:
        section_value = normalize_prompt_section_value(normalized.get(key, ""), cleanup)
        normalized[key] = section_value
        if section_value:
            section_tokens = prompt_value_to_tokens(section_value, cleanup, dedupe)
            normalized[key] = ", ".join(section_tokens)
            if include_character_in_positive or key != "character":
                positive_tokens.extend(section_tokens)
        section_lines.append(f"{key}: {normalized[key]}")

    negative_tokens = prompt_value_to_tokens(normalized.get("negative", ""), cleanup, dedupe)
    normalized["negative"] = ", ".join(negative_tokens)

    if dedupe:
        positive_tokens = dedupe_prompt_tokens(positive_tokens)

    positive_prompt = format_positive_prompt(positive_tokens, format_mode)

    section_lines.append(f"negative: {normalized['negative']}")
    section_lines.append(f"format_mode: {normalized['format_mode']}")
    sections_text = "\n".join(section_lines)

    return (positive_prompt, normalized["negative"], sections_text)


def encode_conditioning(clip, text: str):
    if clip is None:
        raise ValueError("Prompt encoding requires CLIP; load a matching text encoder for diffusion-only models.")

    try:
        tokens = clip.tokenize(text or "")
        return clip.encode_from_tokens_scheduled(tokens)
    except torch.cuda.OutOfMemoryError:
        # ComfyUI's executor recognizes OOM by type to report it and free memory.
        raise
    except Exception as error:
        raise RuntimeError("CLIP prompt encoding failed. Check the text encoder, CLIP type, and prompt syntax.") from error


def apply_clip_skip(clip, clip_skip: int):
    """Return the CLIP with A1111-style clip skip applied and the skip actually recorded."""
    applied_clip_skip = max(0, int(clip_skip or 0))
    if clip is None or applied_clip_skip == 0:
        return clip, 0
    clip = clip.clone()
    clip.clip_layer(-applied_clip_skip)
    return clip, applied_clip_skip


def empty_conditioning():
    return [[None, {}]]
