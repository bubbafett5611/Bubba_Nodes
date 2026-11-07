import io
import json
import urllib.error
from unittest.mock import MagicMock

import pytest
import torch
from PIL import Image
from comfy_api.latest import IO

from src.bubba_nodes.models import BubbaMetadata, BubbaPipe
from src.bubba_nodes.server import immich
from src.bubba_nodes.nodes.immich_upload import BubbaImmichUpload


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(immich, "_root", lambda: tmp_path)
    return tmp_path


def test_settings_normalize_and_preserve_key(root):
    immich.save_settings("http://localhost:2283/", "secret")
    assert immich._config() == {"url": "http://localhost:2283/api", "api_key": "secret"}
    immich.save_settings("http://localhost:2283/api", "")
    assert immich._config()["api_key"] == "secret"
    with pytest.raises(ValueError):
        immich.save_settings("https://another-server", "")


def test_manual_capture_and_retry_partial_batch(root, monkeypatch):
    immich.save_settings("http://localhost:2283", "secret")
    upload = MagicMock(side_effect=["asset-1", RuntimeError("offline"), "asset-2"])
    monkeypatch.setattr(immich, "_upload", upload)
    images = torch.zeros((2, 4, 4, 3))
    cls = BubbaImmichUpload.PREPARE_CLASS_CLONE({"hidden_inputs": {IO.Hidden.unique_id: "42"}})
    result = cls.execute(pipe=BubbaPipe(image=images, metadata=BubbaMetadata(seed=42)))
    assert result.result[0].image is images
    assert result.ui["immich_status"] == ["staged"]
    upload.assert_not_called()
    with Image.open(immich.staging_directory("42") / "bubba_001.png") as image:
        assert json.loads(image.info["bubba_metadata"])["seed"] == 42
    with pytest.raises(RuntimeError):
        immich.send_staged_payload("42")
    result = immich.send_staged_payload("42")
    assert result["asset_ids"] == ["asset-1", "asset-2"]
    assert upload.call_count == 3
    immich.send_staged_payload("42")
    assert upload.call_count == 3


def test_auto_upload_and_explicit_override(root, monkeypatch):
    immich.save_settings("https://photos.example.com", "secret")
    monkeypatch.setattr(immich, "_upload", lambda *args: "asset-1")
    cls = BubbaImmichUpload.PREPARE_CLASS_CLONE({"hidden_inputs": {IO.Hidden.unique_id: "43"}})
    images = torch.ones((1, 4, 4, 3))
    result = cls.execute(pipe=BubbaPipe(image=torch.zeros_like(images)), image=images, auto_upload=True)
    assert result.result[0].image is images
    assert result.ui["immich_status"] == ["sent"]


def test_auto_failure_retains_capture(root):
    cls = BubbaImmichUpload.PREPARE_CLASS_CLONE({"hidden_inputs": {IO.Hidden.unique_id: "44"}})
    result = cls.execute(image=torch.zeros((1, 4, 4, 3)), auto_upload=True)
    assert result.ui["immich_status"] == ["error"]
    assert (immich.staging_directory("44") / "manifest.json").is_file()


def test_upload_request_and_redacted_http_failure(root, monkeypatch):
    image = root / "test.png"
    image.write_bytes(b"image-data")
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value = io.BytesIO(b'{"id":"asset-1"}')
    monkeypatch.setattr(immich.urllib.request, "build_opener", lambda *args: opener)
    config = {"url": "https://photos.example.com/api", "api_key": "secret"}
    assert immich._upload(config, image, "2026-10-25T12:00:00+00:00") == "asset-1"
    request = opener.open.call_args.args[0]
    assert request.full_url.endswith("/api/assets")
    assert request.get_header("X-api-key") == "secret"
    assert b'name="assetData"' in request.data
    assert b'name="fileCreatedAt"' in request.data
    assert b"image-data" in request.data
    opener.open.side_effect = urllib.error.HTTPError(request.full_url, 401, "secret", {}, io.BytesIO(b"secret"))
    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        immich._upload(config, image, "today")
    assert "secret" not in str(error.value)


def test_staging_rejects_traversal(root):
    with pytest.raises(ValueError):
        immich.staging_directory("../escape")


def test_subgraph_capture_id_is_accepted_without_colon_in_path(root):
    path = immich.staging_directory("12:5")
    assert path.name == "12.5"
    assert immich.staging_directory("12:5:3").name == "12.5.3"
    for value in ("12:", ":5", "12.5", "12::5"):
        with pytest.raises(ValueError):
            immich.staging_directory(value)
