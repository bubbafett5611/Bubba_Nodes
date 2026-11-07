from __future__ import annotations

from .paths import get_filename_list


def _nodes():
    try:
        import nodes  # type: ignore

        return nodes
    except Exception as error:  # pragma: no cover - only hit in broken Comfy runtime
        raise RuntimeError("Bubba Nodes requires ComfyUI core nodes for this operation.") from error


def checkpoint_names() -> list[str]:
    return get_filename_list("checkpoints")


def diffusion_model_names() -> list[str]:
    return get_filename_list("diffusion_models")


def clip_types() -> list[str]:
    """Use the single-encoder loader's advertised choices, not its internal enum."""
    return list(_nodes().CLIPLoader.INPUT_TYPES()["required"]["type"][0])


def weight_dtypes() -> list[str]:
    return list(_nodes().UNETLoader.INPUT_TYPES()["required"]["weight_dtype"][0])


def image_color_spaces() -> list[str]:
    from comfy_extras.nodes_images import ImageColorSpace

    return list(next(i for i in ImageColorSpace.GET_SCHEMA().inputs if i.id == "source").options)


def convert_image_color_space(image, source: str, destination: str):
    from comfy_extras.nodes_images import ImageColorSpace

    return ImageColorSpace.execute(image, source, destination).result[0]


def save_image_advanced(images, prefix, format_settings, prompt, metadata):
    import av
    from comfy_api.latest import IO
    from comfy_extras.nodes_images import SaveImageAdvanced

    codec = "libsvtav1" if format_settings["format"] == "avif" else format_settings["format"]
    try:
        av.CodecContext.create(codec, "w")
    except Exception as error:
        raise ValueError(f"The installed ComfyUI/PyAV runtime lacks the {codec} encoder; no substitute format was written.") from error
    if format_settings["format"] == "png" and "parameters" in metadata:
        return _save_png_with_raw_parameters(images, prefix, format_settings, prompt, metadata)

    prepared = SaveImageAdvanced.PREPARE_CLASS_CLONE(
        {
            "hidden_inputs": {
                IO.Hidden.prompt: prompt,
                IO.Hidden.extra_pnginfo: metadata,
            }
        }
    )
    return prepared.execute(images, prefix, format_settings).ui


def _save_png_with_raw_parameters(images, prefix, settings, prompt, metadata):
    """Core's JSON-only metadata API cannot encode A1111's raw parameters text."""
    import json
    import struct
    import zlib
    from pathlib import Path
    from PIL.PngImagePlugin import PngInfo
    import folder_paths
    from comfy.cli_args import args
    from comfy_extras.nodes_images import _encode_image

    folder, name, counter, subfolder, _ = folder_paths.get_save_image_path(
        prefix, folder_paths.get_output_directory(), images[0].shape[1], images[0].shape[0]
    )
    chunks = PngInfo()
    if not args.disable_metadata:
        if prompt is not None:
            chunks.add_text("prompt", json.dumps(prompt))
        for key, value in metadata.items():
            chunks.add_text(key, str(value) if key == "parameters" else json.dumps(value))
    extra = b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)) for kind, data, *_ in chunks.chunks
    )
    results = []
    for index, image in enumerate(images):
        encoded = _encode_image(image, "png", settings["bit_depth"], "sRGB")
        end = 8 + 12 + struct.unpack(">I", encoded[8:12])[0]
        encoded = encoded[:end] + extra + encoded[end:]
        while True:
            filename = f"{name.replace('%batch_num%', str(index))}_{counter:05}.png"
            try:
                with (Path(folder) / filename).open("xb") as handle:
                    handle.write(encoded)
                break
            except FileExistsError:
                counter += 1
        results.append({"filename": filename, "subfolder": subfolder, "type": "output"})
        counter += 1
    return {"images": results}


def load_image_pixels(image):
    from pathlib import Path
    import av
    import torch
    from .paths import get_annotated_filepath

    path = Path(get_annotated_filepath(image))
    with path.open("rb") as handle:
        header = handle.read(26)
    if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) == 26 and header[24] == 16:
        # Core's generic video color conversion loses several 16-bit code values.
        # Keep integer PNG decoding integer until the final normalization.
        has_alpha = header[25] in (4, 6)
        with av.open(str(path)) as container:
            frames = [
                torch.from_numpy(frame.to_ndarray(format="rgba64le" if has_alpha else "rgb48le").astype("float32") / 65535.0)
                for frame in container.decode(video=0)
            ]
        if not frames:
            raise ValueError("PNG contains no decodable image frames.")
        pixels = torch.stack(frames)
        mask = 1 - pixels[..., 3] if has_alpha else torch.zeros(pixels.shape[:3])
        return pixels[..., :3], mask
    return _nodes().LoadImage().load_image(image)


def empty_image_latent(model, width, height, batch_size):
    import torch

    fmt = model.get_model_object("latent_format")
    if fmt.latent_dimensions not in (2, 3):
        raise ValueError("This latent constructor supports image models only; use the model's native latent node.")
    ratio = fmt.spacial_downscale_ratio
    if width % ratio or height % ratio:
        raise ValueError(f"Image dimensions must be divisible by this model's latent downscale ratio ({ratio}).")
    shape: tuple[int, ...] = (batch_size, fmt.latent_channels, height // ratio, width // ratio)
    if fmt.latent_dimensions == 3:
        shape = shape[:2] + (1,) + shape[2:]
    return {"samples": fmt.fix_empty_latent(torch.zeros(shape))}


def load_checkpoint(ckpt_name: str):
    return _nodes().CheckpointLoaderSimple().load_checkpoint(ckpt_name)


def load_checkpoint_components(ckpt_name: str, output_clip: bool, output_vae: bool):
    """Like CheckpointLoaderSimple, but skips building a bundled CLIP/VAE that will be replaced."""
    import comfy.sd
    from .paths import get_folder_paths, get_full_path_or_raise

    model, clip, vae, _clipvision = comfy.sd.load_checkpoint_guess_config(
        get_full_path_or_raise("checkpoints", ckpt_name),
        output_vae=output_vae,
        output_clip=output_clip,
        embedding_directory=[str(path) for path in get_folder_paths("embeddings")],
    )
    return model, clip, vae


def load_diffusion_model(diffusion_model_name: str, weight_dtype: str = "default"):
    return _nodes().UNETLoader().load_unet(diffusion_model_name, weight_dtype)[0]


def vae_names() -> list[str]:
    nodes = _nodes()
    return list(nodes.VAELoader.vae_list(nodes.VAELoader))


def load_vae(vae_name: str):
    return _nodes().VAELoader().load_vae(vae_name)[0]


def load_clip(clip_name: str, clip_type: str, device: str = "default"):
    return _nodes().CLIPLoader().load_clip(clip_name, type=clip_type, device=device)[0]


class LoraApplier:
    def __init__(self) -> None:
        self._loader = _nodes().LoraLoader()

    def apply(self, model, clip, lora_name: str, strength_model: float, strength_clip: float):
        return self._loader.load_lora(model, clip, lora_name, strength_model, strength_clip)


def common_ksampler(model, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, *, denoise=1.0, **window):
    """`window` may carry disable_noise, start_step, last_step, and force_full_denoise."""
    return _nodes().common_ksampler(
        model,
        seed,
        steps,
        cfg,
        sampler_name,
        scheduler,
        positive,
        negative,
        latent,
        denoise=denoise,
        **window,
    )


def encode_inpaint_conditioning(positive, negative, pixels, vae, mask, noise_mask: bool = True):
    return _nodes().InpaintModelConditioning().encode(positive, negative, pixels, vae, mask, noise_mask)


def multiply_conditioning(conditioning, multiplier: float):
    return _nodes().ConditioningMultiply().multiply(conditioning, multiplier)[0]


def load_upscale_model(upscale_model_name: str):
    from comfy_extras.nodes_upscale_model import UpscaleModelLoader  # type: ignore

    return UpscaleModelLoader.execute(upscale_model_name)[0]


def upscale_with_model(upscale_model, image):
    from comfy_extras.nodes_upscale_model import ImageUpscaleWithModel  # type: ignore

    return ImageUpscaleWithModel.execute(upscale_model, image)[0]
