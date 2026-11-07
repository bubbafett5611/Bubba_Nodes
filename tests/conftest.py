import os
import re
import shutil
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

COMFY_ROOT = Path(os.environ.get("COMFY_ROOT", str(Path(__file__).resolve().parents[3])))
sys.path.insert(0, str(COMFY_ROOT))


def _install_runtime_mocks():
    from comfy_api.latest import IO, UI

    # Mock ComfyUI nodes module used by checkpoint/sampler nodes.
    mock_nodes = MagicMock()
    mock_nodes.CheckpointLoaderSimple = MagicMock()
    mock_nodes.LoraLoader = MagicMock()
    mock_nodes.ConditioningMultiply = MagicMock()
    mock_nodes.common_ksampler = MagicMock()
    mock_nodes.InpaintModelConditioning = MagicMock()
    mock_nodes.CLIPLoader.INPUT_TYPES.return_value = {"required": {"type": (["stable_diffusion", "qwen_image", "moss_image"],)}}
    mock_nodes.UNETLoader.INPUT_TYPES.return_value = {
        "required": {"weight_dtype": (["default", "fp8_e4m3fn", "fp8_e4m3fn_fast", "fp8_e5m2"],)}
    }
    sys.modules["nodes"] = mock_nodes

    # Mock sampler and scheduler lists supplied by ComfyUI internals.
    comfy_module = types.ModuleType("comfy")
    comfy_samplers = types.ModuleType("comfy.samplers")

    class _MockKSampler:
        SAMPLERS = ["euler", "dpmpp_2m"]
        SCHEDULERS = ["normal", "karras"]

    comfy_samplers.KSampler = _MockKSampler  # type: ignore[attr-defined]
    comfy_module.samplers = comfy_samplers  # type: ignore[attr-defined]
    import torch

    management = types.ModuleType("comfy.model_management")
    management.intermediate_device = lambda: "cpu"
    management.intermediate_dtype = lambda: torch.float32
    comfy_module.model_management = management
    sys.modules["comfy.model_management"] = management
    node_helpers = types.ModuleType("node_helpers")
    node_helpers.pillow = lambda fn, arg: fn(arg)
    sys.modules["node_helpers"] = node_helpers

    sys.modules["comfy"] = comfy_module
    sys.modules["comfy.samplers"] = comfy_samplers

    # Keep the real public V3 API; only replace UI operations that write files.
    IO.NodeOutput.__iter__ = lambda self: iter(self.args)

    ui = UI
    preview_result = MagicMock()
    preview_result.as_dict.return_value = {"images": []}
    ui.PreviewImage = MagicMock(return_value=preview_result)
    preview_text_result = MagicMock()
    preview_text_result.as_dict.side_effect = lambda: {"text": [str(ui.PreviewText.call_args.args[0] or "")]}
    ui.PreviewText = MagicMock(return_value=preview_text_result)

    save_result = MagicMock()
    save_result.as_dict.return_value = {"images": []}
    ui.ImageSaveHelper.get_save_images_ui = MagicMock(return_value=save_result)

    # Mock folder_paths used by combo loader and server routes.
    folder_paths = types.ModuleType("folder_paths")
    folder_paths.get_filename_list = lambda kind: []  # type: ignore[attr-defined]
    folder_paths.get_folder_paths = lambda kind: []  # type: ignore[attr-defined]
    folder_paths.get_full_path = lambda kind, name: None  # type: ignore[attr-defined]
    folder_paths.get_full_path_or_raise = (
        lambda kind, name: str(Path(name)) if Path(name).is_file() else (_ for _ in ()).throw(FileNotFoundError(name))
    )
    folder_paths.models_dir = str(Path.cwd() / "models")  # type: ignore[attr-defined]
    folder_paths.get_input_directory = lambda: str(Path.cwd())
    folder_paths.get_output_directory = lambda: str(Path.cwd())
    folder_paths.get_temp_directory = lambda: str(Path.cwd())
    folder_paths.get_user_directory = lambda: str(Path.cwd() / "user")
    folder_paths.filter_files_content_types = lambda files, kinds: files
    folder_paths.get_annotated_filepath = lambda path: path
    folder_paths.exists_annotated_filepath = lambda path: Path(path).exists()
    sys.modules["folder_paths"] = folder_paths

    # Mock comfy_extras.nodes_upscale_model used by BubbaUpscaler.
    comfy_extras_module = types.ModuleType("comfy_extras")
    nodes_upscale_model = types.ModuleType("comfy_extras.nodes_upscale_model")
    nodes_upscale_model.UpscaleModelLoader = MagicMock()  # type: ignore[attr-defined]
    nodes_upscale_model.ImageUpscaleWithModel = MagicMock()  # type: ignore[attr-defined]
    comfy_extras_module.nodes_upscale_model = nodes_upscale_model  # type: ignore[attr-defined]
    sys.modules["comfy_extras"] = comfy_extras_module
    sys.modules["comfy_extras.nodes_upscale_model"] = nodes_upscale_model
    nodes_images = types.ModuleType("comfy_extras.nodes_images")
    nodes_images.ImageColorSpace = MagicMock()
    nodes_images.ImageColorSpace.GET_SCHEMA.return_value = types.SimpleNamespace(
        inputs=[types.SimpleNamespace(id="source", options=["sRGB", "linear", "HDR", "HDR PQ", "HDR LogC3", "HDR ACEScct"])]
    )
    sys.modules["comfy_extras.nodes_images"] = nodes_images

    # Mock comfy.utils used by BubbaUpscaler for common_upscale.
    comfy_utils = types.ModuleType("comfy.utils")
    comfy_utils.common_upscale = MagicMock(side_effect=lambda t, w, h, m, c: t)  # type: ignore[attr-defined]
    comfy_module.utils = comfy_utils  # type: ignore[attr-defined]
    sys.modules["comfy.utils"] = comfy_utils


_install_runtime_mocks()

# Add the project root directory to Python path
# This allows the tests to import the project
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def pytest_sessionstart(session):
    """Ensure runtime mocks are in place at the start of the session."""
    _install_runtime_mocks()


@pytest.fixture
def tmp_path(request):
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.name).strip("_") or "test"
    temp_root = Path(__file__).resolve().parents[1] / ".test_tmp" / "tmp_path"
    temp_path = temp_root / safe_name
    shutil.rmtree(temp_path, ignore_errors=True)
    temp_path.mkdir(parents=True, exist_ok=True)
    try:
        yield temp_path
    finally:
        shutil.rmtree(temp_path, ignore_errors=True)
