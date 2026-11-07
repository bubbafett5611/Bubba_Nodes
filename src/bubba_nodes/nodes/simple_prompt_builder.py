from comfy_api.latest import IO

from ..models import BubbaMetadata, BubbaPipe
from ..models.pipe import resolve_pipe_value
from ..utils.prompting import (
    clean_prompt_value,
    split_prompt_tokens,
    dedupe_prompt_tokens,
    encode_conditioning,
)
from ..utils.prompt_expansion import PromptCombinationResult, PromptExpansionResult, expand_prompt_combinations, expand_prompt_text


_EXPANSION_RANDOM = "Random one combination"
_EXPANSION_SWEEP = "Try all combinations"


class BubbaSimplePromptBuilder(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        pipe, metadata = IO.Custom("BUBBA_PIPE"), IO.Custom("BUBBA_METADATA")
        return IO.Schema(
            node_id="BubbaSimplePromptBuilder",
            display_name="Bubba Simple Prompt Builder",
            category="Bubba Nodes/Prompt",
            description="Builds prompts with deterministic choices and wildcards, then cleans and encodes them.",
            inputs=[
                pipe.Input("pipe", optional=True),
                metadata.Input("metadata", optional=True),
                IO.Clip.Input("clip", optional=True),
                IO.String.Input("positive", default="", multiline=True, extra_dict={"bubba.autocomplete": {}}),
                IO.String.Input("negative", default="", multiline=True, extra_dict={"bubba.autocomplete": {"group": "negative"}}),
                IO.Int.Input("prompt_seed", default=-1, min=-1, max=2**32 - 1, control_after_generate=True),
                IO.Combo.Input("expansion_mode", options=[_EXPANSION_RANDOM, _EXPANSION_SWEEP], default=_EXPANSION_RANDOM),
                IO.Int.Input("sweep_index", default=0, min=0, max=0xFFFFFFFFFFFFFFFF),
                IO.Boolean.Input("cleanup", default=True),
                IO.Boolean.Input("dedupe", default=True),
                IO.Boolean.Input("queue_next_until_done", default=False),
                IO.Boolean.Input("show_sweep_confirmation", default=True),
                IO.Boolean.Input("sweep_wrap", default=False),
            ],
            outputs=[
                pipe.Output("pipe"),
                metadata.Output("metadata"),
                IO.Conditioning.Output("positive"),
                IO.Conditioning.Output("negative"),
                IO.String.Output("positive_prompt"),
                IO.String.Output("negative_prompt"),
                IO.String.Output("expansion_report"),
                IO.Int.Output("sweep_index"),
                IO.Int.Output("sweep_count"),
                IO.Boolean.Output("sweep_done"),
            ],
        )

    @classmethod
    def execute(
        cls,
        positive,
        negative,
        cleanup,
        dedupe,
        prompt_seed=-1,
        expansion_mode=_EXPANSION_RANDOM,
        sweep_index=0,
        queue_next_until_done=False,
        show_sweep_confirmation=True,
        sweep_wrap=False,
        pipe=None,
        metadata=None,
        clip=None,
    ):
        source_pipe = BubbaPipe.coerce(pipe)
        resolved_clip = resolve_pipe_value(clip, source_pipe.clip, "clip")
        source_metadata = BubbaMetadata.coerce(metadata if metadata is not None else source_pipe.metadata)
        expansion_seed = int(prompt_seed) if int(prompt_seed) >= 0 else int(source_metadata.seed or 0)
        sweep_mode = str(expansion_mode or _EXPANSION_RANDOM) == _EXPANSION_SWEEP

        if sweep_mode:
            positive_combinations = expand_prompt_combinations(positive)
            negative_combinations = expand_prompt_combinations(negative)
            selected_index, sweep_count, sweep_done = cls._resolve_sweep_index(
                sweep_index,
                positive_combinations.count,
                negative_combinations.count,
                sweep_wrap,
            )
            positive_index, negative_index = cls._combination_indexes(
                selected_index,
                positive_combinations.count,
                negative_combinations.count,
            )
            positive_prompt = cls._process(positive_combinations.combinations[positive_index], cleanup, dedupe)
            negative_prompt = cls._process(negative_combinations.combinations[negative_index], cleanup, dedupe)
            expansion_report = cls._format_sweep_report(
                positive_combinations,
                negative_combinations,
                positive_prompt,
                negative_prompt,
                selected_index,
                sweep_count,
                sweep_done,
                bool(queue_next_until_done),
                bool(show_sweep_confirmation),
            )
        else:
            positive_expansion = expand_prompt_text(positive, seed=expansion_seed, field_name="positive")
            negative_expansion = expand_prompt_text(negative, seed=expansion_seed, field_name="negative")
            positive_prompt = cls._process(positive_expansion.resolved_text, cleanup, dedupe)
            negative_prompt = cls._process(negative_expansion.resolved_text, cleanup, dedupe)
            selected_index = 0
            sweep_count = 1
            sweep_done = True
            expansion_report = cls._format_expansion_report(
                positive_expansion,
                negative_expansion,
                positive_prompt,
                negative_prompt,
            )

        positive_conditioning = encode_conditioning(resolved_clip, positive_prompt)
        negative_conditioning = encode_conditioning(resolved_clip, negative_prompt)

        updated_metadata = source_metadata.updated(
            positive_prompt=positive_prompt,
            negative_prompt=negative_prompt,
        )
        updated_pipe = source_pipe.updated(
            clip=resolved_clip,
            positive=positive_conditioning,
            negative=negative_conditioning,
            positive_prompt=positive_prompt,
            negative_prompt=negative_prompt,
            metadata=updated_metadata,
        )

        return IO.NodeOutput(
            updated_pipe,
            updated_metadata,
            positive_conditioning,
            negative_conditioning,
            positive_prompt,
            negative_prompt,
            expansion_report,
            selected_index,
            sweep_count,
            sweep_done,
            ui={
                "bubba_sweep": [
                    {
                        "enabled": sweep_mode,
                        "queue_next_until_done": bool(queue_next_until_done),
                        "show_confirmation": bool(show_sweep_confirmation),
                        "index": selected_index,
                        "count": sweep_count,
                        "done": sweep_done,
                        "positive_count": positive_combinations.count if sweep_mode else 1,
                        "negative_count": negative_combinations.count if sweep_mode else 1,
                        "positive_prompt": positive_prompt,
                        "negative_prompt": negative_prompt,
                    }
                ]
            },
        )

    @staticmethod
    def _process(text: str, cleanup: bool, dedupe: bool) -> str:
        if cleanup:
            text = clean_prompt_value(text)
        if dedupe:
            tokens = split_prompt_tokens(text)
            tokens = dedupe_prompt_tokens(tokens)
            text = ", ".join(tokens)
        return text

    @staticmethod
    def _format_expansion_report(
        positive: PromptExpansionResult,
        negative: PromptExpansionResult,
        final_positive: str,
        final_negative: str,
    ) -> str:
        sections = [
            positive.format_report("Positive"),
            f"Positive final: {final_positive}",
            negative.format_report("Negative"),
            f"Negative final: {final_negative}",
        ]
        return "\n\n".join(sections)

    @staticmethod
    def _resolve_sweep_index(sweep_index: int, positive_count: int, negative_count: int, sweep_wrap: bool) -> tuple[int, int, bool]:
        total = max(1, int(positive_count) * int(negative_count))
        raw_index = max(0, int(sweep_index or 0))
        if raw_index >= total:
            if sweep_wrap:
                raw_index %= total
            else:
                raise ValueError(f"Bubba prompt sweep index {raw_index} is outside the {total} available combination(s).")
        return raw_index, total, raw_index >= total - 1

    @staticmethod
    def _combination_indexes(sweep_index: int, positive_count: int, negative_count: int) -> tuple[int, int]:
        negative_total = max(1, int(negative_count))
        positive_total = max(1, int(positive_count))
        positive_index = min(positive_total - 1, int(sweep_index) // negative_total)
        negative_index = int(sweep_index) % negative_total
        return positive_index, negative_index

    @staticmethod
    def _format_sweep_report(
        positive: PromptCombinationResult,
        negative: PromptCombinationResult,
        final_positive: str,
        final_negative: str,
        sweep_index: int,
        sweep_count: int,
        sweep_done: bool,
        queue_next_until_done: bool,
        show_sweep_confirmation: bool,
    ) -> str:
        sections = [
            positive.format_report("Positive"),
            negative.format_report("Negative"),
            f"Sweep index: {sweep_index}",
            f"Sweep count: {sweep_count}",
            f"Sweep done: {sweep_done}",
            f"Queue next until done: {queue_next_until_done}",
            f"Show confirmation: {show_sweep_confirmation}",
            f"Positive final: {final_positive}",
            f"Negative final: {final_negative}",
        ]
        return "\n\n".join(sections)
