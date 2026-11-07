import pytest

from src.bubba_nodes.models import BubbaPipe
from src.bubba_nodes.utils import preset_store
from src.bubba_nodes.nodes.prompt_preset import BubbaPromptPreset


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(preset_store, "get_user_directory", lambda: tmp_path)
    return tmp_path


def test_save_then_load_round_trip():
    saved = BubbaPromptPreset.execute("1girl", "bad", " portrait ", "save").result
    assert saved[-1] == "Saved preset 'portrait'"
    pipe, metadata, positive, negative, _ = BubbaPromptPreset.execute(
        "", "", "portrait", "load", pipe=BubbaPipe(positive_prompt="old")
    ).result
    assert (positive, negative, pipe.positive_prompt, metadata.positive_prompt) == ("1girl", "bad", "1girl", "1girl")


def test_save_falls_back_to_pipe_prompts_and_keeps_other_presets():
    BubbaPromptPreset.execute("a", "", "one", "save")
    BubbaPromptPreset.execute("", "", "two", "save", pipe=BubbaPipe(positive_prompt="from pipe", negative_prompt="neg"))
    assert preset_store.read_store("prompt_presets.json") == {
        "one": {"positive": "a", "negative": ""},
        "two": {"positive": "from pipe", "negative": "neg"},
    }


def test_missing_or_blank_name_errors():
    with pytest.raises(ValueError, match="not found"):
        BubbaPromptPreset.execute("", "", "nope", "load")
    with pytest.raises(ValueError, match="required"):
        BubbaPromptPreset.execute("", "", " ", "save")
