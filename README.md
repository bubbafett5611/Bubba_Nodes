# Bubba Nodes

## Current runtime contract

This modernization targets **ComfyUI v0.42.1 or newer**. Historical workflows are
not supported: recreate affected graphs using the current sockets and widgets.
Existing Bubba PNG metadata and legacy saved-data fields remain supported.
Use the matching ComfyUI environment (PyTorch 2.7+ and PyAV 17+); do not replace
its CUDA build with a separate CPU installation for this pack. Python 3.12 is
the tested CI runtime. Follow core's dependency requirements when updating.
The native Image Compare widget requires **Settings → Modern Node Design (Nodes 2.0)**.
Model, LoRA, and latent-size selectors open Bubba's custom menus directly from
the selector, including favorites and previews, in either renderer. No separate
Browse buttons are added. Nodes 2.0 selector events use the same menu builders
as the original canvas menus.

**Bubba Image Color Space** explicitly converts between core-advertised color
spaces. Save Image defaults to PNG8 and also offers PNG16, EXR half/full float,
and still AVIF. Select the input color space and compatible bit depth explicitly.
EXR preserves extended scene-linear values; PNG/AVIF inputs must be within [0,1].
AVIF is lossy and the installed core encoder does not support alpha: use PNG or
EXR for RGBA. Load returns RGB and the core inverted-alpha MASK convention.
Non-PNG Bubba metadata uses a same-basename `.bubba.json` sidecar; embedded Bubba
metadata takes precedence. Global ComfyUI metadata suppression applies to both.
Keep sidecars beside their images when moving or renaming saved artifacts.
The PNG16 precision path also preserves animated PNG frames.

Overlays, watermarking, comparison sheets, and pixel-art processing are SDR-only.
They reject nonfinite/out-of-range pixels; explicitly convert HDR to sRGB first.
Checkpoint merging/saving accepts compatible ordinary floating-point layouts,
not packed/quantized checkpoints or mismatched architecture/configuration data.
Loading support alone does not establish that a checkpoint can safely be merged.

See [implementation evidence](docs/modernization_implementation_evidence.md) for
executed tests and outstanding acceptance checks; the migration is not yet fully verified.

### Pixel Art

Four Pillow/NumPy-based nodes are available under **Bubba Nodes/Image/Pixel Art**:

- **Bubba Pixel Art Cleanup** samples a grid using `pixel_size` and optional X/Y offsets.
  `Auto` estimates a regular grid from the first image and uses it for the whole batch;
  uncertain detection falls back to pixel size 1. Manual mode is the reliable choice
  for irregular generated art. Optional color reduction uses one palette for the batch.
  `output_scale` enlarges the result by an integer factor with nearest-neighbor sampling.
- **Bubba Palette Extract** extracts up to 256 shared colors from reference images,
  excluding fully transparent pixels. Connect its `palette` output to Palette Apply.
  Its `swatches` image shows the palette; its pipe retains the original image.
- **Bubba Palette Apply** maps images to the connected palette with no dithering,
  Floyd-Steinberg, or Bayer 4x4 dithering. Strength 1 uses only palette RGB colors;
  lower strengths blend with the original. Alpha is preserved.
- **Bubba Dither Pattern** defaults to **Palette dithering**, extracting 16 colors
  from the batch and applying Pillow Floyd-Steinberg error diffusion. Connect a
  `palette` from Palette Extract to use reference colors instead. `colors` only
  controls extraction when no palette is connected. Select `Ordered` to use
  Bayer, 45-degree clustered halftone, checkerboard, or a custom MASK pattern.
  Ordered strength adapts to palette spacing. `amount=1` gives full dithering;
  smaller nonzero amounts reduce dithering while retaining palette colors.
  **Pattern texture** adds a subtle pattern without reducing colors (try Bayer,
  size 8, amount 0.25). **Uniform levels** retains the stylized per-channel effect,
  with `levels` controlling the number of steps. `grayscale` applies in all modes.
  Zero amount bypasses processing. Pattern size/scale/custom masks only apply to
  Ordered and the two pattern-based modes, not Floyd-Steinberg. Custom masks tile
  across the image; supply one mask or one per image. Alpha and the pipe's existing
  mask are preserved when still applicable. Recreate historical graphs using
  the current schema; old widget serialization is not a supported contract.

Example: sampler pipe -> Pixel Art Cleanup -> Palette Apply -> Save Image or Immich Upload.
Use a separate reference image with Palette Extract to supply Palette Apply's palette.
Explicit image inputs override pipe images. Processing preserves generation metadata,
clears stale latents, and clears masks when dimensions change. Grid sampling rounds
dimensions up to whole cells and clamps border samples; non-divisible dimensions can
slightly change aspect ratio. Save as PNG to retain exact colors and transparency.

### Immich Upload

Configure **Bubba: Immich Connection** in ComfyUI settings with your Immich server URL
and an API key with `asset.upload` permission. Credentials are saved in
`user/bubba_nodes/immich/settings.json` on the ComfyUI server, outside workflows.

Add **Bubba Immich Upload** and connect an image batch or a pipe. Run the workflow
once to capture images, then click **Upload Latest Now**, or enable `auto_upload`
to upload when the node executes. **Clear Captured Images** removes the local
capture. PNG uploads include Bubba metadata. Failed uploads retain the capture;
retrying skips images already uploaded from that capture to the same destination.

Custom ComfyUI nodes for prompt authoring, checkpoint/LoRA loading, pipe-based generation workflows, metadata-aware overlays, upscaling, and save/load helpers.

## What Is Included

This extension targets ComfyUI v0.42.1+ and registers nodes through the public `comfy_api.latest` V3 extension API.
It registers 61 nodes:

- Bubba Pipe In
- Bubba Pipe Out
- Bubba Pipe Switch
- Bubba Seed Control
- Bubba Sampler Controls
- Bubba Sampler Preset
- Bubba Filename
- Bubba Empty Latent (Preset Sizes)
- Bubba Checkpoint Loader
- Bubba Combo Loader
- Bubba Diffusion Model Loader
- Bubba Diffusion Combo Loader
- Bubba Diffusion Model Compare Loader
- Bubba Model Compare Loader
- Bubba Model Components Override
- Bubba Checkpoint Merge
- Bubba Triple Checkpoint Merge
- Bubba Save Checkpoint
- Bubba Merge Naming Helper
- Bubba Checkpoint Fingerprint
- Bubba Merge Preview Prompt Runner
- Bubba LoRA Loader
- Bubba LoRA Stack
- Bubba Pipe Text Encode
- Bubba Conditioning Multiply
- Bubba Conditioning Ops
- Bubba VAE Encode
- Bubba KSampler
- Bubba Hires Fix
- Bubba VAE Decode
- Bubba Detailer
- Bubba Character Prompt Builder
- Bubba Simple Prompt Builder
- Bubba Prompt Preset
- Bubba Prompt Randomizer
- Bubba Prompt Cleaner
- Bubba Prompt Inspector
- Bubba Metadata Edit
- Bubba Metadata Debug
- Bubba View Text
- Bubba Image Resize
- Bubba Image Batch Select
- Bubba Mask Ops
- Bubba Upscaler (ESRGAN)
- Bubba Tiled KSampler Upscaler (Seam Fix)
- Bubba Image Compare
- Bubba Image Color Space
- Bubba Pixel Art Cleanup
- Bubba Palette Extract
- Bubba Palette Apply
- Bubba Dither Pattern
- Bubba Model Compare Sheet
- Bubba XY Sweep
- Bubba Load Image (With Metadata)
- Bubba Load Image Folder
- Bubba Save Image
- Bubba Save Model Preview
- Bubba Discord Webhook
- Bubba Immich Upload
- Bubba Add Text Overlay (Metadata)
- Bubba Watermark Overlay

## Features

- Set a clean relative save prefix (file name, optional folders) on the metadata and pipe.
- Build and unpack `BUBBA_PIPE` objects for advanced graph wiring.
- Generate empty latents from preset dimensions with optional orientation swap, and store them in the pipe.
- Carry generation state through a `BUBBA_PIPE` object for cleaner graphs.
- Fan one shared seed out to multiple samplers, with native after-generate control and the same Manual Random Seed button as Bubba KSampler.
- Fan shared steps, CFG, sampler, scheduler, and denoise settings directly into multiple KSampler branches.
- Load images and extract embedded Bubba metadata from PNG text into a pipe.
- Load checkpoints while recording the selected checkpoint name in pipe metadata.
- Load checkpoint, optional external VAE, optional external CLIP/text encoder, and optional CLIP skip in one node.
- Merge checkpoint files with weighted or A + (B - C) recipes, fingerprint source checkpoints, name merge outputs, save merged safetensors files, and preview merges with repeatable prompt cases.
- Apply one LoRA or a six-slot LoRA stack while appending each applied LoRA name to pipe metadata.
- Scale positive and/or negative conditioning through a pipe-aware wrapper around ComfyUI Conditioning Multiply.
- Build positive and negative prompts from simple text inputs, structured character sections, or JSON-backed randomizer categories.
- Normalize and dedupe prompt tags while preserving first occurrence order.
- Inspect prompts for token count, duplicate tags, shared positive/negative tags, and simple conflicts.
- Run KSampler, measure sampling time, update pipe metadata, and optionally decode an image into the pipe when a VAE is available.
- Upscale with ESRGAN/spandrel models, or refine every overlapping tile through an actual checkpoint model and KSampler before feather-blended seam fixing.
- Compare two image batches in the frontend with an A/B splitter.
- **Bubba Hires Fix** upscales the pipe latent (`scale_by`, latent `upscale_method`), runs a second sampling pass with its own seed/steps/CFG/sampler/scheduler/denoise (default 0.5), and decodes when a VAE is available. Place it between Bubba KSampler and Bubba Detailer/Upscaler. Metadata records the second-pass settings and accumulates sampler time.
- **Bubba Pipe Switch** passes pipe A or pipe B (`use_b`); only the chosen branch is evaluated.
- **Bubba Pipe Text Encode** re-encodes the pipe prompts with the pipe CLIP (optional clip skip); non-empty text overrides the pipe prompt.
- **Bubba Conditioning Ops** combines, concats, zeroes out, or sets the area of the positive or negative conditioning.
- **Bubba Image Resize / Mask Ops / Image Batch Select** are pipe-aware image utilities (scale/stretch/crop/pad, grow/shrink/blur/invert/threshold, batch slicing).
- **Bubba Load Image Folder** loads one image per run from an input subfolder (wrapping index). **Bubba Load Image** now also reads A1111 `parameters` text and ComfyUI `prompt` graphs when no Bubba metadata is present.
- **Bubba Prompt Preset** and **Bubba Sampler Preset** save/load named presets in `user/bubba_nodes/`; Sampler Preset can also read settings from image metadata. Extra Prompt Inspector conflict pairs go in `prompt_conflicts.json` there as `{"pairs": [["a", "b"]]}`.
- **Bubba KSampler** gained `start_step`/`end_step`, `add_noise`, `return_leftover_noise` (refiner handoff), and `use_mask` inpainting. **Bubba Detailer** gained `use_mask`, per-label `label_denoise`, and optional `sam_model` refinement (tightens each detection with a Meta `sam_vit_*.pth` checkpoint from the `sams` folder, prompted by its box). **Bubba Watermark** gained text, rotation, and tiling. **Bubba XY Sweep** gained `lora_strength` and `positive_suffix` axes. **Bubba Metadata Edit** gained `clear_generation`.
- **Bubba Metadata Edit** overrides `notes`, `save_prefix`, `seed`, `model_name`, `vae_name`, and `clip_name`, and can clear the LoRA list. Empty text fields and a seed of -1 leave existing values unchanged; `notes_mode` replaces, appends to, or clears the notes.
- **Bubba VAE Encode** and **Bubba VAE Decode** move between the pipe's image and latent. Encode resolves `image`, `mask`, and `vae` from sockets or the pipe, attaches the mask as the latent noise mask for inpainting, and enables img2img (Load Image -> Encode -> KSampler with denoise < 1). A non-zero `tile_size` uses tiled encode/decode for large images.
- **Bubba XY Sweep** samples every X/Y combination of seed, steps, CFG, denoise, sampler, or scheduler (comma-separated values, up to 64 images) and returns a labeled grid plus the individual images in `cells`. The grid settings are recorded in the metadata `notes`.
- Load four checkpoints into independent comparison pipes, optionally replace CLIP/VAE components per branch, then compose generated images into a labeled horizontal, vertical, or 2x2 comparison sheet.
- Add text overlays from metadata fields.
- Add watermark overlays with anchor, scale, opacity, offsets, and optional mask support.
- Save images normally or as previews, with optional ComfyUI workflow metadata, optional A1111/Civitai-compatible `parameters` metadata, Bubba PNG metadata, saved path output, and save status output.
- Capture an image batch plus Bubba metadata and send it to a named Discord webhook profile automatically or later without rerunning the workflow.
- Use in-node autocomplete for Bubba multiline prompt fields, backed by local CSV tag data and embedding names.

## Installation

### Option 1: ComfyUI-Manager

1. Install [ComfyUI](https://docs.comfy.org/get_started).
2. Install [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager).
3. Search for Bubba Nodes in ComfyUI-Manager and install.
4. Restart ComfyUI.

### Option 2: Manual Install

1. Clone this repo into your ComfyUI custom nodes directory:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/bubbafett5611/bubba_nodes.git
```

2. Restart ComfyUI.

3. If dependencies are missing in your ComfyUI Python environment, install them using the same interpreter ComfyUI runs with:

```bash
python -m pip install -r requirements.txt
```

If you use a dedicated ComfyUI venv/conda env, run that command from inside the active ComfyUI environment.

### Optional Detailer Dependency

Bubba Detailer uses Ultralytics detector models from `models/ultralytics/bbox` or `models/ultralytics/segm`.
Ultralytics `.pt` files are Python pickles and can run code when loaded, so only place detector models from sources you trust in these folders.
If the Detailer node reports that `ultralytics` is missing, install it into the same Python environment that runs ComfyUI:

```bash
python -m pip install "ultralytics>=8.0,<9"
```

Then restart ComfyUI.

## Quick Workflow Example

1. Use Bubba Combo Loader or Bubba Checkpoint Loader to create a pipe with the model stack.
2. Apply one or more Bubba LoRA Loader nodes, or use Bubba LoRA Stack for a compact multi-LoRA setup.
3. Use Bubba Simple Prompt Builder, Bubba Character Prompt Builder, or Bubba Prompt Randomizer to update pipe prompts and conditioning.
4. Optionally run Bubba Prompt Cleaner and Bubba Prompt Inspector before sampling.
5. Generate a latent with Bubba Empty Latent (Preset Sizes), which writes the latent back to the pipe.
6. Sample with Bubba KSampler using the pipe latent, so sampler settings, seed, timing, and optional decoded image are written back to the pipe.
7. Optionally use Bubba Detailer, either Bubba Upscaler, Bubba Tiled KSampler Upscaler, Bubba Add Text Overlay (Metadata), or Bubba Watermark Overlay.
8. Save with Bubba Save Image using the pipe image and embedded metadata.
9. Reload later with Bubba Load Image (With Metadata), which recreates a pipe from embedded metadata.

## Model Comparison

1. Optionally place `Bubba Seed Control` near the branch point and wire its integer output to each KSampler seed input. Its after-generate selector and Manual Random Seed button match Bubba KSampler.
2. Place `Bubba Sampler Controls` beside it and fan its five outputs into each KSampler's steps, CFG, sampler, scheduler, and denoise inputs.
3. Select one to four checkpoints in `Bubba Model Compare Loader`; leave unused slots at `None`. Optionally connect an existing pipe first to fork its latent, image, mask, prompt text, and generation metadata into every comparison branch. Disable `replace_clip` or `replace_vae` to preserve that component from the incoming pipe instead of using each checkpoint's bundled component.
4. `Bubba Model Components Override` can also be placed before the compare loader: it accepts a partial pipe with no model, attaches an external CLIP/VAE, and passes the pipe onward. Disable the Compare Loader's replacement toggles to preserve those prepared components. Alternatively, place the override after the loader when only one branch needs different components. Selections left at `None` preserve the corresponding pipe component.
5. Apply any LoRAs normally after the loader or component override, then route each pipe through its own prompt and sampler branch.
6. Connect the completed pipes to `Bubba Model Compare Sheet`. Explicit image inputs can override the image carried by any pipe.
7. Choose automatic, horizontal, vertical, or 2x2 layout plus image fitting, spacing, background, font size, and label corner.
8. Connect the resulting pipe or image to `Bubba Save Image` to save the labeled sheet. The first image in each connected batch is used for the comparison.

## Tiled KSampler Upscaling

`Bubba Tiled KSampler Upscaler (Seam Fix)` follows an Ultimate SD Upscale-style redraw pipeline. It resolves the decoded image, checkpoint model, VAE, and positive/negative conditioning from the pipe or explicit overrides; pixel-upscales the complete image; then sequentially VAE-encodes, samples, decodes, and softly composites contextual tiles. A connected `image` or `latent` overrides the pipe; a latent is decoded only when no image is used. Optional boundary passes have their own denoise, blur, and padding settings: `band_pass` redraws `seam_fix_width` bands over each seam, while `half_tile` redraws tile-sized regions offset by half a tile (ignoring `seam_fix_width`), and `half_tile_plus_intersections` also redraws each tile corner. The final image and its re-encoded latent are written back to the pipe.

For a 512px-native model, good starting values are 512x512 tiles, 32px context (`overlap`), 8px mask blur, and 0.15-0.25 redraw denoise. Start with seam fixing disabled; if boundaries remain visible, try `band_pass` with 0.1-0.2 seam denoise, 64px seam width, 8px blur, and 32px padding. The same seed is deliberately reused for each tile to avoid discontinuous tile-specific noise patterns.

## Discord Webhook

1. Open ComfyUI settings and find `Bubba: Discord Webhook Profiles`.
2. Save a profile name and its Discord webhook URL. URLs are stored under the ComfyUI user directory and are not returned to the browser or written into workflows.
3. Add `Bubba Discord Webhook` at the end of a workflow and connect a pipe, or connect image and metadata overrides.
4. Enter the saved profile name in `webhook_profile`.
5. Enable `enabled` for automatic delivery. When disabled, the latest image batch is still captured on disk.
6. Use `Send Latest Now` on the node to deliver the captured batch without queueing or rerunning the workflow. `Clear Captured Images` removes that node's staged batch.

Webhook failures are shown on the node without failing the completed generation. Large batches are split across Discord messages, and prompt fields are truncated to Discord's field limits.
Disable `include_embed` to send only the optional message and image attachments without the metadata embed.

## Metadata Notes

- Workflow state is represented by the typed `BUBBA_PIPE` object.
- Serialized provenance is represented by the typed `BUBBA_METADATA` object inside the pipe.
- Pipe-aware nodes use explicit socket overrides first, then pipe values, then node defaults or clear errors.
- Pipe inputs are optional on nodes that can create a fresh pipe or use explicit overrides. Bubba Pipe Out requires a pipe because its only job is unpacking one.
- Metadata currently includes `schema_version`, `model_name`, `clip_skip`, `sampler_time_seconds`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `seed`, `positive_prompt`, `negative_prompt`, `loras`, and `save_prefix`.
- Older saved metadata that uses `filepath` is still accepted and migrated to `save_prefix`.
- Bubba Metadata Debug displays pretty JSON directly on the node and still outputs the same text for wiring.
- Bubba View Text displays connected multiline strings directly on the node and passes the text through unchanged.
- Bubba Save Image embeds metadata into PNG text under `bubba_metadata`.
- Bubba Save Image can also embed ComfyUI `prompt` and `workflow` metadata when `save_workflow_metadata` is enabled.
- Bubba Save Image can also embed an A1111/Civitai-compatible `parameters` text block when `save_a1111_metadata` is enabled.
- The Save Image node shows a frontend metadata warning when connected Bubba metadata is empty/default, or when PNG metadata embedding fails for one or more saved files.
- Bubba Load Image (With Metadata) reads `bubba_metadata` from PNG text and reconstructs `BUBBA_METADATA`.

## Prompt Notes

- Supported `format_mode` values are `booru`, `prose`, and `hybrid`.
- Bubba Simple Prompt Builder supports deterministic inline choices such as `{red|blue|green}`.
- It also expands file wildcards such as `__lighting__` and `__locations/nightclub__` from `src/bubba_nodes/data/wildcards`.
- Bundled species wildcards include dog and cat breeds, wild canids, felids, foxes, dragons, mythological species, fantasy humanoids, fictional hybrids, and cryptids under the `__species/...__` namespace.
- Use `__species/all_species__` for a flattened, deduplicated master wildcard where every bundled species tag has an equal chance of selection.
- Wildcard files contain one choice per line; blank lines and lines beginning with `#` are ignored.
- A `prompt_seed` of `-1` inherits `metadata.seed`, then falls back to `0`. Non-negative values explicitly control prompt expansion, and the after-generate control can keep, increment, decrement, or randomize it.
- Escape prompt syntax with a backslash, for example `\{red|blue\}` or `\__lighting__`.
- Wildcards and inline choices can expand recursively up to a safe depth. Missing files and recursive cycles are reported without executing arbitrary code.
- `cleanup` normalizes whitespace and separators before prompt output.
- `dedupe` removes duplicate tags case-insensitively while preserving the first spelling/order.
- Prompt Inspector outputs:
  - `token_count`
  - `duplicate_tags`
  - `conflict_warnings`
  - `formatted_preview`
- Prompt conflict warnings currently include:
  - tags that appear in both positive and negative prompts
  - simple pair checks such as solo/multiple people, male/female, day/night, indoors/outdoors, and safe/nsfw
- Bubba multiline prompt fields show lightweight tag chips and hints while typing.
- The prompt helper shows exact tag count plus a lightweight estimated token count, such as `8 tags · ~42 tokens`.
- Duplicate tags are marked in amber.
- Tags shared between positive and negative fields on the same node are marked in red.
- Simple local conflicts such as day/night and indoors/outdoors are surfaced as red hint chips.

## Autocomplete Notes

- The frontend extension is loaded from [web/comfyui/autocomplete.js](web/comfyui/autocomplete.js).
- Autocomplete is active on Bubba multiline prompt inputs such as positive, negative, appearance, style tags, quality tags, and negative tags.
- Type `__` to browse wildcard files recursively; continuing to type filters the list, and selection inserts the complete token such as `__locations/nightclub__`.
- Type part of a tag to open suggestions.
- Use arrow keys to select, then press Tab or Enter to insert.
- Add custom words from ComfyUI settings using local storage.
- Enable or disable local-tag suggestions with `Bubba: Include Local CSV Tags`.
- Tune checkpoint, empty latent size, and LoRA menus separately with hover preview, dense rows, font scale, icon scale, and max recent-count settings.
- Tag data is read from source-specific CSV files in `web/comfyui/tags/` when available, currently `danbooru.csv` and `e621.csv`.
- If source-specific CSV files are unavailable, autocomplete falls back to the bundled legacy `web/comfyui/danbooru_e621_merged.csv`.
- Use `Bubba: Local CSV Sync + Cache` and `Download Sources + Rebuild Cache` to download the newest configured source CSVs and rebuild browser cache from local files.
- Suggestions are ranked by canonical and alias prefix match, then post count.
- `Bubba: Prompt Tag Chips + Hints` toggles the inline prompt assistant independently from autocomplete.

## Preview Routes

Bubba Nodes registers optional local ComfyUI routes for checkpoint and LoRA previews:

- `/bubba/checkpoint_preview`
- `/bubba/checkpoint_civitai_link`
- `/bubba/lora_preview`
- `/bubba/lora_civitai_link`

Preview lookup checks for sidecar images next to the model file, using `.preview.jpg/.png/.webp` first, then `.jpg/.png/.webp`.

## Node Documentation

Detailed node input/output docs are in [web/docs/Example/en.md](web/docs/Example/en.md).

## Development

Install in editable mode with dev tools:

```bash
cd bubba_nodes
pip install -e .[dev]
pre-commit install
```

Useful commands:

```bash
ruff check .
mypy .
pytest
```

## Tests

Unit tests are located in [tests/test_bubba_nodes.py](tests/test_bubba_nodes.py).

Run tests with:

```bash
pytest
```

On some Windows sandboxed environments, pytest's default temp-folder permissions can block `tmp_path`. The test suite provides a local temp fixture under `.test_tmp/`, which is ignored by git.

## Project Layout

- Nodes: [src/bubba_nodes/nodes](src/bubba_nodes/nodes)
- Models: [src/bubba_nodes/models](src/bubba_nodes/models)
- Utilities: [src/bubba_nodes/utils](src/bubba_nodes/utils)
- Server routes: [src/bubba_nodes/server](src/bubba_nodes/server)
- Tests: [tests](tests)
- Frontend extension: [web/comfyui](web/comfyui)
- Web docs: [web/docs](web/docs)

## Publishing

Package metadata and Comfy registry fields live in [pyproject.toml](pyproject.toml).

If publishing to the Comfy Registry:

1. Verify publisher and metadata under `tool.comfy`.
2. Create a registry API key.
3. Add the token to repository secrets as `REGISTRY_ACCESS_TOKEN`.
4. Trigger your release workflow.

Registry docs: https://docs.comfy.org/registry/publishing
