# Pending Manual Tests

## Bubba Nodes QA audit fixes — 2026-11-27

Fixes landed in `9bbac33`. Unit and CPU integration checks pass; these need a live ComfyUI with real models.

- **Detailer detection colours (bbox model).** Run Bubba Detailer with a face `bbox/*.pt` model on a clear portrait. Expected: the face is detected, at a confidence equal to or higher than before the fix.
- **Detailer segmentation masks (segm model).** Run with a `segm/*.pt` model on a non-square image (for example 1216x832) with two or more people. Expected: the `mask` output lines up with each subject, not shifted or stretched, and the run takes no noticeable extra time per detection.
- **Detailer batch seeds.** Batch of 2 identical images, `max_detections` 2, fixed seed. Expected: the two outputs differ slightly (each detection now gets its own seed) and re-running gives identical results.
- **Discord and Immich nodes inside a subgraph.** Put each send node inside a subgraph and queue once. Expected: the run succeeds (no "Invalid staging ID" error). Then press "Send/Upload Latest Now" and "Clear Captured Images". Expected: both act on the capture just made.
- **Combo Loader with overrides.** Select a checkpoint plus an external CLIP and VAE, and generate. Expected: generation works, and loading is faster and uses less RAM than with both overrides set to "None".
- **Tiled upscaler seam modes.** Upscale 2x with 512 tiles using `band_pass`, then `half_tile`. Expected: `band_pass` matches the old `half_tile` look; `half_tile` redraws larger areas around seams and reports more passes.
- **Tiled upscaler input order.** Connect a latent directly while the pipe also carries an image. Expected: the connected latent is the one upscaled.
- **Tag sync responsiveness.** Run the autocomplete tag sync while a generation is queued. Expected: progress and the queue keep updating during the download.
- **Checkpoint merge memory.** Merge two SDXL checkpoints and watch peak RAM. Expected: lower peak than before (about one checkpoint less); the info text reads "Merged N tensor(s); copied M non-weight tensor(s) from A."
- **Overlay font on Linux.** On a Linux install, run Bubba Add Text Overlay with font size 40. Expected: text renders at the requested size, not as a tiny bitmap font.
