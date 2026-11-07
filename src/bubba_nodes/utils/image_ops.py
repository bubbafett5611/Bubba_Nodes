import numpy as np
import torch
from PIL import Image


def tensor_sample_to_pil(sample: torch.Tensor) -> Image.Image:
    if not sample.is_floating_point() or not torch.isfinite(sample).all() or torch.any(sample < 0) or torch.any(sample > 1):
        raise ValueError("This operation requires finite SDR pixels in [0, 1]; convert HDR to sRGB first.")
    # Round instead of truncating so 8-bit round trips do not darken pixels.
    sample_np = np.rint(255.0 * sample.detach().cpu().float().numpy()).astype(np.uint8)
    return Image.fromarray(sample_np)


def pil_to_tensor_like(image: Image.Image, reference_sample: torch.Tensor, *, device, dtype) -> torch.Tensor:
    if reference_sample.shape[-1] == 4:
        out_arr = np.asarray(image, dtype=np.float32) / 255.0
    else:
        out_arr = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(out_arr).to(device=device, dtype=dtype)


def decode_latent(vae, latent: dict, tile_size: int = 0) -> torch.Tensor:
    samples = latent["samples"]
    if getattr(samples, "is_nested", False):
        samples = samples.unbind()[0]
    if tile_size > 0:
        image = vae.decode_tiled(samples, tile_x=tile_size, tile_y=tile_size, overlap=tile_size // 8)
    else:
        image = vae.decode(samples)
    if len(image.shape) == 5:
        image = image.reshape(-1, image.shape[-3], image.shape[-2], image.shape[-1])
    return image


def pipe_with_edited_image(pipe, source_image: torch.Tensor, output_image: torch.Tensor, **changes):
    """Write an edited image to the pipe, dropping the latent and any mask that no longer match it."""
    from_pipe = source_image is pipe.image
    same_size = tuple(output_image.shape[1:3]) == tuple(source_image.shape[1:3])
    return pipe.updated(
        image=output_image,
        latent=pipe.latent if from_pipe and output_image is source_image else None,
        mask=pipe.mask if from_pipe and same_size else None,
        **changes,
    )
