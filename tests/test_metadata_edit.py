from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes.metadata_edit import BubbaMetadataEdit


def _edit(pipe=None, metadata=None, **overrides):
    args = dict(notes="", save_prefix="", seed=-1, model_name="", vae_name="", clip_name="", notes_mode="Replace", clear_loras=False)
    args.update(overrides)
    return BubbaMetadataEdit.execute(pipe=pipe, metadata=metadata, **args).result


def test_blank_fields_leave_metadata_unchanged():
    metadata = BubbaMetadata(model_name="m", seed=5, notes="n", loras=["a"])
    pipe, result = _edit(pipe=BubbaPipe(metadata=metadata))
    assert result == metadata and pipe.metadata == metadata


def test_sets_fields_and_explicit_metadata_overrides_pipe():
    pipe = BubbaPipe(metadata=BubbaMetadata(model_name="pipe-model"))
    out_pipe, result = _edit(pipe=pipe, metadata=BubbaMetadata(model_name="explicit"), seed=7, vae_name=" vae ", save_prefix="a/b")
    assert (result.model_name, result.seed, result.vae_name, result.save_prefix) == ("explicit", 7, "vae", "a/b")
    assert out_pipe.metadata == result


def test_notes_modes_and_clear_loras():
    metadata = BubbaMetadata(notes="first", loras=["a"], lora_strengths=[[0.5, 0.5]])
    assert _edit(metadata=metadata, notes="second", notes_mode="Append")[1].notes == "first\nsecond"
    assert _edit(metadata=metadata, notes="second")[1].notes == "second"
    assert _edit(metadata=metadata, notes="second", notes_mode="Clear")[1].notes == ""
    cleared = _edit(metadata=metadata, clear_loras=True)[1]
    assert cleared.loras == [] and cleared.lora_strengths == []


def test_clear_generation_keeps_prompts_notes_and_prefix():
    metadata = BubbaMetadata(
        model_name="m", steps=20, seed=5, width=64, loras=["a"], positive_prompt="p", negative_prompt="n", notes="keep", save_prefix="x/y"
    )
    cleared = _edit(metadata=metadata, clear_generation=True, seed=9)[1]
    assert (cleared.model_name, cleared.steps, cleared.width, cleared.loras) == ("", 0, 0, [])
    assert (cleared.positive_prompt, cleared.negative_prompt, cleared.notes, cleared.save_prefix, cleared.seed) == (
        "p",
        "n",
        "keep",
        "x/y",
        9,
    )
