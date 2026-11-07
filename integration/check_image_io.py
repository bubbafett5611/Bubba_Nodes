"""Real CPU codecs and core save/load smoke test; no tests/conftest mocks."""

import asyncio
import json
import struct
import zlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.path.insert(0, str(ROOT))
sys.argv = [sys.argv[0], "--cpu"]

import torch
import av
import folder_paths
from comfy.cli_args import args
from app.assets.manager import NoAssets
from server import PromptServer
from PIL import Image
from src.bubba_nodes.models import BubbaMetadata
from src.bubba_nodes.nodes.save_image import BubbaSaveImage
from src.bubba_nodes.nodes.load_image_with_metadata import BubbaLoadImageWithMetadata
from src.bubba_nodes.nodes.image_color_space import BubbaImageColorSpace


def main():
    work = ROOT / ".test_tmp" / "real_image_io"
    work.mkdir(parents=True, exist_ok=True)
    user = work / "user"
    user.mkdir(exist_ok=True)
    folder_paths.set_output_directory(str(work))
    folder_paths.set_input_directory(str(work))
    folder_paths.set_user_directory(str(user))
    loop = asyncio.new_event_loop()
    PromptServer(loop, NoAssets(args))
    metadata = BubbaMetadata(seed=42, model_name="integration", positive_prompt="test")
    image = torch.linspace(0, 1, 16 * 16 * 3).reshape(1, 16, 16, 3)
    for fmt, depth, space, value, tolerance in [
        ("png", "8-bit", "sRGB", image, 1 / 255),
        ("png", "16-bit", "sRGB", image, 2 / 65535),
        ("exr", "16-bit float", "linear", image * 4 - 1, 0.003),
        ("exr", "32-bit float", "linear", image * 4 - 1, 1e-5),
    ]:
        saved = BubbaSaveImage.execute(
            image=value, metadata=metadata, save_prefix="precision", file_format=fmt, bit_depth=depth, color_space=space
        )
        path = saved.result[2].splitlines()[0]
        loaded = BubbaLoadImageWithMetadata.execute(path)
        assert loaded.result[3].seed == 42, (fmt, depth, "metadata")
        error = (loaded.result[1].cpu() - value).abs().max().item()
        assert error <= tolerance, (fmt, depth, error)
        print(f"PASS {fmt} {depth}: max error {error:g}; metadata seed 42")
    raw = BubbaSaveImage.execute(image=image, metadata=metadata, save_prefix="a1111", save_a1111_metadata=True)
    with Image.open(raw.result[2]) as png:
        assert png.info["parameters"].startswith("test")
        assert json.loads(png.info["bubba_metadata"])["seed"] == 42
    converted = BubbaImageColorSpace.execute(image=image, source="sRGB", destination="linear").result[1]
    restored = BubbaImageColorSpace.execute(image=converted, source="linear", destination="sRGB").result[1]
    assert torch.allclose(image, restored.cpu(), atol=1e-5)
    print("PASS raw A1111 metadata and sRGB/linear round trip")
    linear = torch.full((1, 16, 16, 3), 0.5)
    for space in ("HDR", "HDR PQ", "HDR LogC3", "HDR ACEScct"):
        encoded = BubbaImageColorSpace.execute(image=linear, source="linear", destination=space).result[1]
        decoded = BubbaImageColorSpace.execute(image=encoded, source=space, destination="linear").result[1]
        assert torch.allclose(decoded, linear, atol=2e-4), (space, (decoded - linear).abs().max())
        print(f"PASS explicit linear/{space} conversion round trip")

    # Two independently encoded full RGB16 frames: verify the precision path does
    # not silently discard animation after the first frame.
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    animated = work / "precision_animation.png"
    payload = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 16, 2, 0, 0, 0))
    payload += chunk(b"acTL", struct.pack(">II", 2, 0))
    for index, value in enumerate((12345, 54321)):
        sequence = 0 if index == 0 else 1
        payload += chunk(b"fcTL", struct.pack(">IIIIIHHBB", sequence, 2, 2, 0, 0, 1, 10, 0, 0))
        data = zlib.compress((b"\0" + struct.pack(">H", value) * 6) * 2)
        payload += chunk(b"IDAT", data) if index == 0 else chunk(b"fdAT", struct.pack(">I", 2) + data)
    animated.write_bytes(payload + chunk(b"IEND", b""))
    frames = BubbaLoadImageWithMetadata.execute(str(animated)).result[1]
    assert frames.shape == (2, 2, 2, 3), frames.shape
    assert torch.allclose(frames[:, 0, 0, 0], torch.tensor([12345, 54321]) / 65535, atol=1e-7)
    print("PASS RGB16 animated PNG: both frames retain exact integer-code precision")
    avif_image = torch.full((1, 64, 64, 3), 0.5)
    for depth in ("8-bit YUV420", "10-bit YUV420"):
        saved = BubbaSaveImage.execute(
            image=avif_image, metadata=metadata, save_prefix="avif", file_format="avif", bit_depth=depth, color_space="sRGB"
        )
        loaded = BubbaLoadImageWithMetadata.execute(saved.result[2])
        assert loaded.result[3].seed == 42
        assert torch.allclose(loaded.result[1], avif_image, atol=0.03)
        print(f"PASS AVIF {depth}: still image and metadata round trip (lossy tolerance 0.03)")
    for space, transfer in (("HDR", 18), ("HDR PQ", 16)):
        saved = BubbaSaveImage.execute(
            image=avif_image, metadata=metadata, save_prefix="avif_hdr", file_format="avif", bit_depth="10-bit YUV420", color_space=space
        )
        with av.open(saved.result[2]) as container:
            context = container.streams.video[0].codec_context
            assert context.color_trc == transfer, (space, context.color_trc)
            assert context.color_primaries == 9, (space, context.color_primaries)
            assert context.colorspace == 9, (space, context.colorspace)
            frame = next(container.decode(video=0))
            assert frame.format.name == "yuv420p10le", frame.format.name
        loaded = BubbaLoadImageWithMetadata.execute(saved.result[2])
        assert torch.isfinite(loaded.result[1]).all() and loaded.result[3].seed == 42
        print(f"PASS AVIF {space}: 10-bit BT.2020 transfer signaling, core decode and metadata")
    rgba = torch.cat([image, image[..., :1] * 0.75 + 0.1], dim=-1)
    for fmt, depth, space, tolerance in [("png", "16-bit", "sRGB", 2 / 65535), ("exr", "32-bit float", "linear", 1e-5)]:
        saved = BubbaSaveImage.execute(
            image=rgba, metadata=metadata, save_prefix="alpha", file_format=fmt, bit_depth=depth, color_space=space
        )
        loaded = BubbaLoadImageWithMetadata.execute(saved.result[2])
        assert torch.allclose(loaded.result[1], rgba[..., :3], atol=tolerance), (fmt, "straight RGB")
        assert torch.allclose(loaded.result[2], 1 - rgba[..., 3], atol=tolerance), (fmt, "inverted mask")
        print(f"PASS {fmt}: straight alpha and core inverted-mask convention")
    args.disable_metadata = True
    try:
        saved = BubbaSaveImage.execute(image=image, metadata=metadata, save_prefix="no_metadata", save_a1111_metadata=True)
        with Image.open(saved.result[2]) as png:
            assert "bubba_metadata" not in png.info and "parameters" not in png.info
        saved = BubbaSaveImage.execute(
            image=image, metadata=metadata, save_prefix="no_metadata", file_format="exr", bit_depth="32-bit float", color_space="linear"
        )
        assert not Path(saved.result[2]).with_suffix(".bubba.json").exists()
        print("PASS global metadata suppression: PNG and EXR sidecar")
    finally:
        args.disable_metadata = False
    loop.close()


if __name__ == "__main__":
    main()
