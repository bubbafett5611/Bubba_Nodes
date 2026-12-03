import json
from typing import Any, Mapping

from pydantic import BaseModel, Field, field_validator, model_validator

# TODO(optimize): Consider a lightweight validation cache for repeated coercions of identical metadata payloads.


CURRENT_METADATA_SCHEMA_VERSION = 1


class BubbaMetadata(BaseModel):
    """Metadata container for generation info, prompts, and workflow state."""

    schema_version: int = Field(default=CURRENT_METADATA_SCHEMA_VERSION, ge=1, description="Bubba metadata schema version")

    # Generation info - populated by sampler
    model_name: str = Field(default="", description="Model/checkpoint name used for generation")
    clip_skip: int = Field(default=0, ge=0, description="Number of CLIP layers to skip during encoding")
    sampler_time_seconds: float = Field(default=0.0, ge=0.0, description="Time taken for sampling in seconds")
    steps: int = Field(default=0, ge=0, description="Number of sampling steps")
    cfg: float = Field(default=0.0, ge=0.0, description="Classifier-free guidance scale")
    sampler_name: str = Field(default="", description="Name of the sampler algorithm")
    scheduler: str = Field(default="", description="Noise scheduler used")
    denoise: float = Field(default=0.0, ge=0.0, le=1.0, description="Denoising strength (0-1)")
    seed: int = Field(default=0, ge=0, description="Random seed for generation")
    vae_name: str = Field(default="", description="External VAE name, empty when the checkpoint's VAE is used")
    clip_name: str = Field(default="", description="External CLIP/text encoder name, empty when the checkpoint's CLIP is used")
    width: int = Field(default=0, ge=0, description="Output image width in pixels")
    height: int = Field(default=0, ge=0, description="Output image height in pixels")

    # Prompt info - populated by prompt builders
    positive_prompt: str = Field(default="", description="Positive prompt used for generation")
    negative_prompt: str = Field(default="", description="Negative prompt used for generation")

    # LoRA info - appended by each BubbaLoraLoader in the chain
    loras: list[str] = Field(default_factory=list, description="LoRA names applied during generation, in order")

    lora_strengths: list[list[float]] = Field(default_factory=list, description="[model, clip] strength for each entry in loras")

    # Workflow info
    save_prefix: str = Field(default="", description="Relative output folder/name prefix")
    notes: str = Field(default="", description="Free-form notes")

    # XY sweep provenance - set by BubbaXYSweep so viewers can rebuild the grid from saved cells
    sweep_id: str = Field(default="", description="Shared ID of every image from one XY sweep run")
    sweep_x_labels: list[str] = Field(default_factory=list, description="Column labels, e.g. ['cfg=4', 'cfg=6']")
    sweep_y_labels: list[str] = Field(default_factory=list, description="Row labels; empty for a single-row sweep")
    sweep_index: int = Field(default=-1, ge=-1, description="Row-major cell index; -1 for the labelled sheet")

    # Content rating - set by BubbaContentRating at save time
    content_rating: str = Field(default="", description="'' (not analysed), 'sfw', 'questionable' or 'nsfw'")
    nsfw_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Strongest NSFW evidence, 0-1")
    nsfw_regions: list[dict[str, Any]] = Field(
        default_factory=list, description="Detected regions: {label, score, box: [x1, y1, x2, y2] normalised 0-1, source}"
    )

    model_config = {
        "str_strip_whitespace": True,
        "extra": "ignore",
        "json_schema_extra": {
            "examples": [
                {
                    "schema_version": CURRENT_METADATA_SCHEMA_VERSION,
                    "model_name": "model.safetensors",
                    "seed": 42,
                    "steps": 20,
                    "cfg": 7.5,
                    "sampler_name": "euler",
                    "scheduler": "karras",
                    "save_prefix": "2026-01/01/ComfyUI",
                }
            ]
        },
    }

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_fields(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        data = dict(value)
        if "save_prefix" not in data and "filepath" in data:
            data["save_prefix"] = data.get("filepath")
        data.pop("filepath", None)
        return data

    @field_validator("schema_version", mode="before")
    @classmethod
    def coerce_schema_version(cls, v: Any) -> int:
        try:
            parsed = int(v)
            return parsed if parsed >= 1 else CURRENT_METADATA_SCHEMA_VERSION
        except (ValueError, TypeError):
            return CURRENT_METADATA_SCHEMA_VERSION

    @field_validator("steps", "seed", "clip_skip", "width", "height", mode="before")
    @classmethod
    def coerce_int(cls, v: Any) -> int:
        try:
            parsed = int(v)
            return parsed if parsed >= 0 else 0
        except (ValueError, TypeError):
            return 0

    @field_validator("cfg", "sampler_time_seconds", "denoise", mode="before")
    @classmethod
    def coerce_float(cls, v: Any) -> float:
        try:
            parsed = float(v)
            return max(0.0, parsed)
        except (ValueError, TypeError):
            return 0.0

    @field_validator("sweep_index", mode="before")
    @classmethod
    def coerce_sweep_index(cls, v: Any) -> int:
        try:
            return max(-1, int(v))
        except (ValueError, TypeError):
            return -1

    @field_validator("sweep_x_labels", "sweep_y_labels", mode="before")
    @classmethod
    def coerce_labels(cls, v: Any) -> list[str]:
        return [str(item) for item in v] if isinstance(v, list) else []

    @field_validator("content_rating", mode="before")
    @classmethod
    def coerce_content_rating(cls, v: Any) -> str:
        value = str(v or "").strip().lower()
        return value if value in {"sfw", "questionable", "nsfw"} else ""

    @field_validator("nsfw_score", mode="before")
    @classmethod
    def coerce_score(cls, v: Any) -> float:
        try:
            return min(1.0, max(0.0, float(v)))
        except (ValueError, TypeError):
            return 0.0

    @field_validator("nsfw_regions", mode="before")
    @classmethod
    def coerce_regions(cls, v: Any) -> list[dict[str, Any]]:
        regions = []
        for item in v if isinstance(v, list) else []:
            if not isinstance(item, Mapping):
                continue
            try:
                box = [min(1.0, max(0.0, float(x))) for x in item.get("box", [])][:4]
                score = min(1.0, max(0.0, float(item.get("score", 0))))
            except (TypeError, ValueError):
                continue
            if len(box) == 4:
                regions.append(
                    {
                        "label": str(item.get("label", "")),
                        "score": round(score, 4),
                        "box": [round(x, 4) for x in box],
                        "source": str(item.get("source", "")),
                    }
                )
        return regions

    @field_validator("loras", mode="before")
    @classmethod
    def coerce_loras(cls, v: Any) -> list[str]:
        if isinstance(v, list):
            return [str(item).strip() for item in v if item]
        if isinstance(v, str):
            # Handle comma-separated string fallback
            return [s.strip() for s in v.split(",") if s.strip()]
        return []

    @field_validator(
        "model_name",
        "vae_name",
        "clip_name",
        "notes",
        "sampler_name",
        "scheduler",
        "positive_prompt",
        "negative_prompt",
        "save_prefix",
        mode="before",
    )
    @classmethod
    def coerce_text(cls, v: Any) -> str:
        return str(v or "").strip()

    @field_validator("lora_strengths", mode="before")
    @classmethod
    def coerce_lora_strengths(cls, v: Any) -> list[list[float]]:
        if not isinstance(v, list):
            return []
        pairs = []
        for item in v:
            try:
                model_strength, clip_strength = (float(x) for x in item)
            except (TypeError, ValueError):
                model_strength = clip_strength = 1.0
            pairs.append([model_strength, clip_strength])
        return pairs

    @model_validator(mode="after")
    def align_lora_strengths(self) -> "BubbaMetadata":
        missing = len(self.loras) - len(self.lora_strengths)
        if missing > 0:
            self.lora_strengths = self.lora_strengths + [[1.0, 1.0]] * missing
        elif missing < 0:
            self.lora_strengths = self.lora_strengths[: len(self.loras)]
        return self

    def lora_labels(self) -> list[str]:
        """LoRA names with strengths, e.g. `style (0.8)` or `style (0.8/0.5)`."""
        labels = []
        for name, (model_strength, clip_strength) in zip(self.loras, self.lora_strengths):
            strength = f"{model_strength:g}" if model_strength == clip_strength else f"{model_strength:g}/{clip_strength:g}"
            labels.append(f"{name} ({strength})")
        return labels

    def formatted_sampler_info(self) -> str:
        """Generate formatted sampler info string from individual fields."""
        if self.steps <= 0 and not self.sampler_name and not self.scheduler and self.denoise <= 0.0 and self.seed <= 0:
            return ""

        info = (
            f"Time: {self.sampler_time_seconds:.3f}s  Seed: {self.seed}  Steps: {self.steps}  CFG: {self.cfg}"
            f"  Sampler: {self.sampler_name}  Scheduler: {self.scheduler}  Denoise: {self.denoise}"
        )
        if self.width and self.height:
            info += f"  Size: {self.width}x{self.height}"
        if self.vae_name:
            info += f"  VAE: {self.vae_name}"
        if self.loras:
            info += f"  LoRAs: {', '.join(self.lora_labels())}"
        return info

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "BubbaMetadata":
        """Create BubbaMetadata from a mapping/dict, validating and normalizing fields."""
        return cls(**payload)

    @classmethod
    def from_json(cls, metadata_json: str) -> "BubbaMetadata":
        """Create BubbaMetadata from JSON string."""
        try:
            payload = json.loads(metadata_json or "{}")
        except Exception:
            payload = {}

        if not isinstance(payload, dict):
            payload = {}

        return cls.from_mapping(payload)

    @classmethod
    def coerce(cls, value: Any) -> "BubbaMetadata":
        """Coerce various types into BubbaMetadata."""
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            return cls.from_mapping(value)
        if isinstance(value, str):
            return cls.from_json(value)
        return cls()

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict for serialization."""
        return self.model_dump()

    def to_json(self, pretty: bool = False) -> str:
        """Convert to JSON string for serialization."""
        data = self.to_dict()
        if pretty:
            return json.dumps(data, ensure_ascii=False, indent=2)
        return json.dumps(data, ensure_ascii=False)

    def updated(self, **changes: Any) -> "BubbaMetadata":
        """Return a new BubbaMetadata with specified fields updated."""
        if "filepath" in changes and "save_prefix" not in changes:
            changes["save_prefix"] = changes.pop("filepath")
        data = self.model_dump()
        data.update(changes)
        return BubbaMetadata.from_mapping(data)

    @property
    def filepath(self) -> str:
        """Backward-compatible alias for old workflows and tests."""
        return self.save_prefix
