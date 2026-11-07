import os

import pytest

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.nodes import load_image_folder
from src.bubba_nodes.nodes.load_image_folder import BubbaLoadImageFolder


@pytest.fixture
def input_dir(tmp_path, monkeypatch):
    (tmp_path / "set").mkdir()
    for position, name in enumerate(["b.png", "A.jpg", "c.webp", "notes.txt"]):
        path = tmp_path / "set" / name
        path.write_bytes(b"x")
        os.utime(path, (1000 + position, 1000 + position))
    monkeypatch.setattr(load_image_folder, "get_input_directory", lambda: tmp_path)
    loaded = []

    def fake_load(name):
        loaded.append(name)
        return type("R", (), {"result": (BubbaPipe(), "img", "mask", BubbaMetadata(), "")})()

    monkeypatch.setattr(load_image_folder.BubbaLoadImageWithMetadata, "execute", staticmethod(fake_load))
    return loaded


def test_steps_through_sorted_images_and_wraps(input_dir):
    infos = [BubbaLoadImageFolder.execute("set", index, "name").result[-1] for index in range(4)]
    assert input_dir == ["set/A.jpg", "set/b.png", "set/c.webp", "set/A.jpg"]
    assert infos[0] == "1/3: A.jpg" and infos[3] == "1/3: A.jpg"


def test_newest_sort(input_dir):
    BubbaLoadImageFolder.execute("set", 0, "newest")
    BubbaLoadImageFolder.execute("set", 0, "oldest")
    assert input_dir == ["set/c.webp", "set/b.png"]


def test_rejects_escape_and_empty_folder(input_dir, tmp_path):
    with pytest.raises(ValueError, match="inside"):
        BubbaLoadImageFolder.execute("../outside", 0, "name")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="No images"):
        BubbaLoadImageFolder.execute("empty", 0, "name")


def test_fingerprint_changes_with_index_and_file(input_dir, tmp_path):
    first = BubbaLoadImageFolder.fingerprint_inputs("set", 0, "name")
    assert first != BubbaLoadImageFolder.fingerprint_inputs("set", 1, "name")
    os.utime(tmp_path / "set" / "A.jpg", (5000, 5000))
    assert first != BubbaLoadImageFolder.fingerprint_inputs("set", 0, "name")
