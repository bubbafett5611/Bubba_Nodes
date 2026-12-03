from datetime import datetime

import pytest
import torch

import src.bubba_nodes.nodes.save_image as save_image_module
from src.bubba_nodes.nodes.save_image import BubbaSaveImage, dated_save_prefix


@pytest.fixture
def saved_prefixes(monkeypatch, tmp_path):
    prefixes = []

    def fake_save(images, prefix, settings, prompt, metadata):
        prefixes.append(prefix)
        return {"images": [{"filename": "x_00001_.png", "subfolder": "", "type": "output"}]}

    monkeypatch.setattr("src.bubba_nodes.compat.core_nodes.save_image_advanced", fake_save)
    monkeypatch.setattr(save_image_module, "get_output_directory", lambda: tmp_path)
    return prefixes


def test_dated_prefix_keeps_only_the_file_name():
    moment = datetime(2026, 3, 7, 23, 59)
    assert dated_save_prefix("Bubba/Simple", moment) == "2026-03/07/Simple"
    assert dated_save_prefix("Simple", moment) == "2026-03/07/Simple"


def test_folder_layout_is_appended_last_and_defaults_to_date():
    inputs = BubbaSaveImage.GET_SCHEMA().inputs
    assert inputs[-1].id == "folder_layout"
    assert inputs[-1].default == "date"


def test_date_layout_saves_into_date_folders(saved_prefixes):
    result = BubbaSaveImage.execute(image=torch.zeros(1, 8, 8, 3), save_prefix="Bubba/Simple", save_workflow_metadata=False)

    expected = dated_save_prefix("Simple")
    assert saved_prefixes == [expected]
    assert result.result[1].save_prefix == expected


def test_save_prefix_layout_keeps_typed_folders(saved_prefixes):
    BubbaSaveImage.execute(
        image=torch.zeros(1, 8, 8, 3), save_prefix="Bubba/Simple", save_workflow_metadata=False, folder_layout="save_prefix"
    )
    assert saved_prefixes == ["Bubba/Simple"]
