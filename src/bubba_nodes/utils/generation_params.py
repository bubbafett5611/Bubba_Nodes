from __future__ import annotations

import json
import re
from typing import Any

from ..models import BubbaMetadata

_FIELD_PATTERN = re.compile(r'\s*([A-Za-z][A-Za-z0-9 ]*?):\s*("(?:[^"\\]|\\.)*"|[^,]*)(?:,|$)')
_LORA_PATTERN = re.compile(r"\s*(.+?):\s*(-?\d+(?:\.\d+)?)\s*(?:,|$)")


def parse_a1111_parameters(text: str) -> BubbaMetadata:
    """Reads A1111-style `parameters` text, including the extras Bubba Save Image writes."""
    lines = text.strip().splitlines()
    if not lines:
        return BubbaMetadata()
    settings = {}
    if re.match(r"\s*Steps:\s*\d+", lines[-1]):
        settings = {key.strip().lower(): value.strip().strip('"') for key, value in _FIELD_PATTERN.findall(lines.pop())}
    positive, negative = [], []
    target = positive
    for line in lines:
        if line.startswith("Negative prompt:"):
            target = negative
            line = line[len("Negative prompt:") :].strip()
        target.append(line)

    width, _, height = settings.get("size", "").partition("x")
    loras, strengths = [], []
    for name, weight in _LORA_PATTERN.findall(settings.get("lora hashes", "")):
        loras.append(name.strip())
        strengths.append([float(weight), float(weight)])
    sampler = settings.get("sampler", "")
    scheduler = settings.get("schedule type", "").lower()
    return BubbaMetadata(
        positive_prompt="\n".join(positive),
        negative_prompt="\n".join(negative),
        steps=settings.get("steps", 0),
        cfg=settings.get("cfg scale", 0),
        seed=settings.get("seed", 0),
        sampler_name=sampler,
        scheduler=scheduler,
        model_name=settings.get("model", ""),
        vae_name=settings.get("vae", ""),
        clip_skip=settings.get("clip skip", 0),
        denoise=settings.get("denoising strength", 0),
        width=width,
        height=height,
        loras=loras,
        lora_strengths=strengths,
    )


def parse_comfy_prompt(prompt: Any) -> BubbaMetadata:
    """Reads the API-format `prompt` graph ComfyUI embeds, using the first sampler found."""
    if isinstance(prompt, str):
        try:
            prompt = json.loads(prompt)
        except ValueError:
            return BubbaMetadata()
    if not isinstance(prompt, dict):
        return BubbaMetadata()
    nodes = {key: node for key, node in prompt.items() if isinstance(node, dict) and "class_type" in node}
    sampler = next((n for n in nodes.values() if n["class_type"] in ("KSampler", "KSamplerAdvanced")), None)
    if sampler is None:
        return BubbaMetadata()
    inputs = sampler.get("inputs", {})

    def linked(value: Any) -> dict:
        if isinstance(value, list) and value and str(value[0]) in nodes:
            return nodes[str(value[0])].get("inputs", {})
        return {}

    def text_of(value: Any) -> str:
        found = linked(value).get("text", "")
        return found if isinstance(found, str) else ""

    changes = {
        "positive_prompt": text_of(inputs.get("positive")),
        "negative_prompt": text_of(inputs.get("negative")),
        "seed": inputs.get("seed", inputs.get("noise_seed", 0)),
        "steps": inputs.get("steps", 0),
        "cfg": inputs.get("cfg", 0),
        "sampler_name": inputs.get("sampler_name", ""),
        "scheduler": inputs.get("scheduler", ""),
        "denoise": inputs.get("denoise", 1.0),
        "model_name": next((str(n["inputs"].get("ckpt_name", "")) for n in nodes.values() if "ckpt_name" in n.get("inputs", {})), ""),
    }
    size = linked(inputs.get("latent_image"))
    if isinstance(size.get("width"), int) and isinstance(size.get("height"), int):
        changes.update(width=size["width"], height=size["height"])
    return BubbaMetadata(**changes)
