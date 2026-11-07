import pytest

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes.sampler_preset import BubbaSamplerPreset
from src.bubba_nodes.utils import preset_store

WIDGETS = dict(seed=5, steps=20, cfg=8.0, sampler_name="euler", scheduler="normal", denoise=1.0)


def _run(mode, name="", **kwargs):
    return BubbaSamplerPreset.execute(name=name, mode=mode, **{**WIDGETS, **kwargs}).result


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(preset_store, "get_user_directory", lambda: tmp_path)


def test_use_values_passes_widgets_through():
    assert _run("use_values")[:6] == (5, 20, 8.0, "euler", "normal", 1.0)


def test_save_then_load_ignores_widget_values_but_not_seed():
    _run("save", "fast", steps=8, cfg=2.0, sampler_name="lcm", scheduler="simple", denoise=0.6)
    assert _run("load", "fast")[:6] == (5, 8, 2.0, "lcm", "simple", 0.6)


def test_load_errors():
    with pytest.raises(ValueError, match="not found"):
        _run("load", "missing")
    with pytest.raises(ValueError, match="required"):
        _run("save", " ")


def test_from_metadata_fills_gaps_from_widgets():
    metadata = BubbaMetadata(seed=42, steps=30, cfg=0, sampler_name="dpmpp_2m", scheduler="karras", denoise=0.0)
    assert _run("from_metadata", metadata=metadata)[:6] == (42, 30, 8.0, "dpmpp_2m", "karras", 1.0)
    pipe = BubbaPipe(metadata=BubbaMetadata(steps=12))
    assert _run("from_metadata", pipe=pipe)[:2] == (5, 12)
