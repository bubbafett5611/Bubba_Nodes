# ComfyUI v0.27.0 → v0.42.1: Bubba Nodes impact review

Status: research and proposed follow-up, **not an implementation or compatibility certification**.  
Reviewed: 2026-10-25. Baseline: v0.27.0. Latest published stable release checked: **v0.42.1**, published 2026-10-19, commit `63be2f9`.  
Scope: the 17 published stable releases after v0.27.0, tagged upstream source, and the current Bubba working tree. This supplements, rather than changes the historical completion claims in, `docs/comfyui_modernization_design.md`.

The latest-release endpoint resolves to [v0.42.1](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.42.1). Unreleased master changes are excluded. Release entries and version tags are not interchangeable: the published-release inventory includes v0.29.2 and v0.33.1 without separate v0.29.1 or v0.33.0 release entries.

## 1. Conclusions

Bubba's native V3 node architecture remains the right foundation. There is no evidence in this release window requiring another pack-wide rewrite or a new compatibility framework. Continue defining nodes in their own functional files, using the public exports of `comfy_api.latest`, and delegating model execution to core where already appropriate.

The largest concrete gap is copied CLIP-type dropdowns. The largest compatibility uncertainties are newer model/quantization formats, GPU memory behavior, and the custom frontend extensions. Many upstream inference improvements should arrive through the existing core delegation without new Bubba implementations, but that is not proof that every model family works through every Bubba node.

| Priority | Finding | Recommended response |
|---|---|---|
| High | Three loader modules duplicate outdated CLIP-type lists | Derive valid choices from the installed core loader contract; preserve saved selections and widget identities |
| High | Required CI still targets v0.26.2/v0.27.0; newer core has only an unpinned warning lane | Add pinned v0.42.1 validation and actual browser workflow tests before declaring support |
| High | Merge/save helpers operate on state dictionaries while quantization and attention metadata have expanded | Detect unsupported packed layouts and test save/reload; never silently merge incompatible formats |
| High | Loader memory internals have changed substantially | Reproduce the old cache failure and reassess the private cache mutation; do not assume a similarly named upstream fix replaces it |
| High | New frontend and dynamic-input validation behavior affect links/widgets | Test old graphs, custom selectors, seed controls, prompt sweeps, and pipe validation end to end |
| Medium | New latent/model families, tokenizer changes, and nested media fixes | Test architecture-specific loading, prompt encoding, latent creation, sampling, and decoding |
| Medium | Security, assets, model directories, and optional governance changed | Audit custom routes and metadata-save ordering; test ordinary and shared model directories |
| Optional | Core comparison UI, LoRA stacks, loops, HDR and new widget types | Adopt only where they improve Bubba workflows without expanding scope or breaking compatibility |

“High” denotes a support/validation gate, not a claim that an exploit or runtime failure has been reproduced.

## 2. Public API and native node contracts

### 2.1 Keep using the public V3 surface

The tagged API still declares `ComfyAPI_latest.STABLE = False`. `latest` means the current development API, not immunity from future changes. The extension/typed schema/`NodeOutput` approach remains present. Bubba should retain native `IO.ComfyNode` implementations, `ComfyExtension`, public UI results, and public progress reporting. Do not import `_io`, `_ui`, or other underscored implementation modules merely because a new feature appears there. [Tagged API](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/comfy_api/latest/__init__.py)

Generic loops arrived in v0.36.0, with heterogeneous list and loop-boundary execution work. DynamicGroup appeared in v0.39.0, followed by dynamic validation/lazy fixes and an explicit move to internal status in v0.40.0. Do **not** use it to resurrect a variable-count Model Compare Loader. Four fixed model selectors with a None option remain a sensible, stable contract. [Loops](https://github.com/Comfy-Org/ComfyUI/pull/16227), [dynamic validation](https://github.com/Comfy-Org/ComfyUI/pull/16377), [DynamicGroup internalization](https://github.com/Comfy-Org/ComfyUI/pull/16811)

New schema/widget facilities include resolution previews and specialized media/compositor types. These are optional capabilities, not required migrations for ordinary image/pipe nodes. Confirm any proposed symbol is exported publicly and exists at the declared minimum supported version before adopting it. Loop-boundary mechanics belong to nodes implementing loop control, not to every node that might run inside a loop. [Resolution preview](https://github.com/Comfy-Org/ComfyUI/pull/16013), [public IO exports](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/comfy_api/latest/_io_public.py)

### 2.2 Compatibility requirements for any follow-up

- Preserve node IDs, display names, socket indices, custom socket types, and saved widget meaning.
- Preserve canonical socket ordering without reordering existing serialized outputs as incidental cleanup.
- Preserve explicit-input-over-pipe precedence and write resolved values into the outgoing pipe.
- Keep primitive sockets and manual metadata overrides usable.
- Test the existing saved-workflow/schema fixtures against real ComfyUI validation, not only a local schema stub.
- Do not add a wrapper or compatibility layer for functionality already available directly in the public API. Extend the existing narrow core boundary only where an actual non-public operation remains necessary.

The prior “list index out of range” validation report is a regression-test input, not evidence that these upstream releases fix it. A saved graph and prompt payload must establish whether it came from stale output indices, frontend conversion, or backend validation.

## 3. Loaders, CLIP, VAE and model comparison

### 3.1 Confirmed stale CLIP choices

Affected files: `src/bubba_nodes/nodes/combo_loader.py`, `model_components_override.py`, and `diffusion_model_loader.py`.

Their copied `_CLIP_TYPES` lists omit core choices. Relative to the inspected lists, `cogvideox`, `lens`, `pixeldit`, `ideogram4`, `boogu`, and `krea2` were already advertised by the v0.27.0 core CLIP loader. The latest loader additionally advertises `joyimage`, `mage`, `minimax`, `yue2`, `flux3`, and `moss_image`. This is partly pre-existing drift, not exclusively a new-release regression. [Baseline loader](https://github.com/Comfy-Org/ComfyUI/blob/v0.27.0/nodes.py), [latest loader](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/nodes.py)

Recommended implementation: obtain options from the installed core loader's advertised contract through the existing core integration helper. Do not enumerate every internal CLIP enum blindly: single- and multi-encoder loaders can have different valid options. Preserve current defaults and serialized labels, and give a clear error for unavailable selections rather than silently switching model families.

Acceptance tests: all three Bubba selectors match the appropriate installed core contract; Anima and Qwen workflows still encode; a newly supported family can load with its correct text encoder/VAE; older supported hosts never see unsupported options.

### 3.2 New model support is not just another dropdown item

Relevant additions and improvements include SeedVR2, JoyImageEdit, MageFlow, MiniMax H3, SenseNova U1.5, Ming Image, Qwen Image 2.1, FLUX.3, and MOSS Image. Anima received inference and adapter improvements. v0.42.1 specifically fixes MOSS template crashes. See the release ledger below.

Bubba's core-backed loaders should inherit recognition supported by their delegated core operations. However, the full path must also supply the right CLIP type, VAE, latent geometry, conditioning, and sampling behavior. A successful model dropdown selection is not a full support claim.

`empty_latent_by_size.py` creates a conventional four-channel, 8× downsampled image latent. Do not equate a matching width/height preset with architecture compatibility. Some core sampling paths adapt inputs, but the correct behavior must be tested per supported family. Prefer core-provided architecture-specific latent behavior where needed, rather than expanding one generic constructor with undocumented assumptions. [MiniMax regular latent support](https://github.com/Comfy-Org/ComfyUI/pull/15677), [latent geometry](https://github.com/Comfy-Org/ComfyUI/pull/16093), [ReferenceMultiLatent](https://github.com/Comfy-Org/ComfyUI/pull/17009)

For `model_compare_loader.py` and `model_components_override.py`, retain four independent branches, None slots, incoming pipe state, and the documented replacement toggles. Test overrides before and after loading. Mixed-family comparison needs valid per-branch components and latents; sharing one CLIP/VAE must never imply universal compatibility.

### 3.3 Prompt encoding needs regression coverage

Core changed Qwen3VL embedding/tokenizer behavior, removed an old `process_tokens` path, and changed tokenizer dependencies. Bubba's prompt helpers already use scheduled encoding where available, which is preferable to copying tokenizer internals. Audit broad TypeError fallback paths: a genuine API/model incompatibility must not silently turn into empty conditioning. [Qwen3VL embeddings](https://github.com/Comfy-Org/ComfyUI/pull/14713), [tokenizer dependency change](https://github.com/Comfy-Org/ComfyUI/pull/15503), [process_tokens removal](https://github.com/Comfy-Org/ComfyUI/pull/15507)

Tests should cover weighted and plain prompts, empty negative prompts, custom embeddings, non-ASCII text, and conditioning/provenance consistency after component replacement.

## 4. Memory management, quantization and sampling

### 4.1 Inherit improvements; reassess private cache repair

Core changed dynamic-patcher unloading, RAM/MRU pinning, delayed pin cleanup, Windows device handling, fast-disk loading, and default text-encoder placement. With dynamic VRAM, text encoders increasingly default to GPU placement; an explicit CPU device selection remains meaningful. These can change peak VRAM and model-switch behavior even when Bubba code is unchanged. [Dynamic patchers](https://github.com/Comfy-Org/ComfyUI/pull/14799), [RAM MRU pinning](https://github.com/Comfy-Org/ComfyUI/pull/15027), [text encoder device](https://github.com/Comfy-Org/ComfyUI/pull/16374), [fast-disk loaders](https://github.com/Comfy-Org/ComfyUI/pull/16425)

`compat/core_nodes.py` currently prunes `comfy.model_management.current_loaded_models` after a particular dead-model failure. This is an unavoidable-internals candidate to **re-evaluate**, not automatically preserve forever. Upstream PR 14822 concerns RAM-pressure eviction/pinning; its title alone does not prove that Bubba's dead-weak-reference failure is fixed. Reproduce the exact failure before removing or retaining the workaround. [Model-reloading fix](https://github.com/Comfy-Org/ComfyUI/pull/14822)

Acceptance: repeated four-model comparisons, None branches, CPU CLIP override, interrupted/restarted execution, and low-VRAM swapping finish without stale objects or unbounded retained memory. Preserve core ownership of caching; do not introduce a second Bubba model cache.

### 4.2 Quantized merge/save is the highest-risk data path

Core added or expanded INT4/W4A8/W6A8 paths, per-layer attention configuration, and LoRA interactions with attention metadata. CPU execution now explicitly excludes several accelerated quantization paths. Weight dtype selection alone does not describe a model's complete storage format. [Per-layer configuration](https://github.com/Comfy-Org/ComfyUI/pull/16419), [LoRA attention configs](https://github.com/Comfy-Org/ComfyUI/pull/16880), [CPU restrictions](https://github.com/Comfy-Org/ComfyUI/pull/17170), [quantization documentation change](https://github.com/Comfy-Org/ComfyUI/pull/17078)

Affected areas: `checkpoint_merge.py`, `checkpoint_save.py`, merge utilities, and `compat/checkpoint_io.py`. Existing merge behavior performs floating-point tensor arithmetic and carries source metadata. That is not sufficient evidence that packed weights, scales, or model-specific attention configuration remain valid after a merge.

Recommended acceptance gate:

1. Define supported merge storage formats explicitly.
2. Reject incompatible packed/quantized layouts before writing a result unless a supported conversion exists.
3. Validate tensor keys/shapes and accompanying configuration, not just dtype.
4. Preserve or regenerate metadata consistently with resulting tensors; do not blindly copy incompatible source-A configuration.
5. Reload and sample a saved ordinary checkpoint; add quantized round trips only for formats intentionally supported.

This is a compatibility risk from source inspection, not a reproduced corruption report. Do not implement speculative dequantization or another model-format framework.

### 4.3 Sampler and decoder behavior

Bubba reads sampler/scheduler options from core, so new choices such as `cfgpp_ud10_ab` should flow through without another hardcoded list. Fixes include ER-SDE scaling, res_multistep noise handling, and nested/audio latent paths. Preserve selected names in metadata and saved workflows; compare deterministic behavior within a pinned version, not bitwise equality across a changed sampler implementation. [CFG++ sampler](https://github.com/Comfy-Org/ComfyUI/pull/15951), [ER-SDE](https://github.com/Comfy-Org/ComfyUI/pull/15428), [res_multistep](https://github.com/Comfy-Org/ComfyUI/pull/15339)

`k_sampler.py`, `detailer.py`, and `tiled_diffusion_upscaler.py` select the first component of nested samples before image decoding. Latest core VAEDecode also selects the visual component this way. Do not label this an arbitrary batch-loss bug without inspecting the structure. Keep image-only scope explicit and test nested visual decoding if such models are supported. [Core VAEDecode](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/nodes.py), [tiled nested decode fix](https://github.com/Comfy-Org/ComfyUI/pull/15477)

## 5. LoRAs, comparison UI and image fidelity

### 5.1 Native LoRA stacks: useful, not a forced replacement

v0.40.0 introduced native LoRA stack work. v0.41.0 briefly disabled then reverted that disable, so the intermediate change is not evidence that stacks are absent from the final release. Evaluate interoperability with Bubba's existing `lora_stack.py` and loader widgets, including ordering and independent model/CLIP strengths. Do not put LoRAs back into Model Compare Loader: users can chain them, as already requested. [Native stacks](https://github.com/Comfy-Org/ComfyUI/pull/16309), [disable](https://github.com/Comfy-Org/ComfyUI/pull/17050), [revert](https://github.com/Comfy-Org/ComfyUI/pull/17054)

If core stacks do not match Bubba's serialized representation, keep the existing node contract and add interoperability only for a demonstrated need. No blanket stack wrapper is required.

### 5.2 Core comparison widget can reduce custom frontend code

Core's Compare Image became non-experimental in v0.34.0. Its tagged implementation uses `IO.ImageCompare.Input` and core preview results. Evaluate this public UI for `image_compare.py`, preserving its node ID and pipe behavior. It is not a replacement for the labeled, multi-model grid/side-by-side output in `model_compare_sheet.py`. [Stabilization](https://github.com/Comfy-Org/ComfyUI/pull/15868), [tagged implementation](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/comfy_extras/nodes_image_compare.py)

Acceptance: existing workflows restore, previews display and update correctly, and export/save behavior remains intact. Remove the old custom transport/UI only after equivalent functionality is verified.

### 5.3 HDR, alpha and output formats need an explicit policy

Core gained AVIF saving, expanded color-space conversion, HDR handling, and half-float EXR defaults. Overlay and upscaler alpha behavior also received fixes. Bubba image helpers frequently convert to clipped 8-bit PIL images; comparison sheets use RGB and currently select a representative image per branch. These are valid SDR behaviors but do not preserve HDR or arbitrary alpha. [SaveImageAdvanced](https://github.com/Comfy-Org/ComfyUI/pull/15891), [color conversion](https://github.com/Comfy-Org/ComfyUI/pull/16135), [EXR](https://github.com/Comfy-Org/ComfyUI/pull/16706), [alpha overlay](https://github.com/Comfy-Org/ComfyUI/pull/15634), [RGBA upscale fix](https://github.com/Comfy-Org/ComfyUI/pull/16500)

Document existing nodes as SDR where appropriate. Add tests for alpha, out-of-range tensors, and batch selection. Do not silently advertise HDR support, or silently alter PNG/provenance semantics by switching save nodes. HDR-preserving implementations would be a separately scoped feature, not required to keep normal PNG workflows working.

## 6. Frontend, metadata, files and deployment

### 6.1 Frontend upgrade is a real integration boundary

The pinned frontend dependency moves from **1.45.20 to 1.55.18**. Bubba's custom model/LoRA menus, overlays, seed button/link conversion, and queue/prompt-sweep hooks need browser-level validation. JavaScript syntax checks alone cannot verify widget ordering, converted inputs, DOM integration, or queue execution. [Baseline requirements](https://github.com/Comfy-Org/ComfyUI/blob/v0.27.0/requirements.txt), [latest requirements](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/requirements.txt)

Test opening existing graphs, choosing models through the custom UI, None selections, refreshing lists, seed randomization/control-after-generate, shared sampler controls, converted combo sockets, queue sweeps, and serialized reload. Include disconnected optional sockets and every compare branch. Upstream combo-validation hardening and dynamic validation changes make this more important, not less. [Combo hardening](https://github.com/Comfy-Org/ComfyUI/pull/15277)

### 6.2 Assets and save metadata ordering

Asset records/content were split, export/scanning improved, and enablement changed during v0.40.0: general opt-in and Windows standalone defaults are not identical. Do not assume the assets system is enabled everywhere. [Asset split](https://github.com/Comfy-Org/ComfyUI/pull/16295), [general enablement](https://github.com/Comfy-Org/ComfyUI/pull/16929), [Windows standalone](https://github.com/Comfy-Org/ComfyUI/pull/16928)

`save_image.py` uses public image-save/preview helpers, then reopens PNGs for custom metadata. Check whether asset indexing/hashing can observe the file before this final write. This is a timing risk to test, not a confirmed race. Also test workflow metadata opt-out: core UI helpers obtain hidden prompt information independently of Bubba's explicit execute arguments. Verify final PNG chunks rather than assuming a UI toggle suppresses every embedding path.

Acceptance: saved PNG reload restores BubbaMetadata, prompt/workflow embedding obeys settings, asset content/hash matches the final file when assets are enabled, and ordinary saves work when disabled. Retain compact metadata serialization compatibility.

### 6.3 Paths, routes and security

v0.28.0 hardened view/user-data/model-preview handling, including path containment and unsafe inline content. Later releases added more containment checks. Audit Bubba's own preview/file routes independently; a core fix does not automatically secure a custom endpoint. The security PR's null-Origin change was reverted, so it should not be cited as a general CSRF fix. [Security patch](https://github.com/Comfy-Org/ComfyUI/pull/14734), [containment helper](https://github.com/Comfy-Org/ComfyUI/pull/15216)

Review `server/checkpoint_preview.py`, `nodes/model_preview_save.py`, and file helpers for traversal, symlink escape, extension/content-type handling, missing files, and read-only model locations. Saving a sibling preview next to a model may legitimately fail in a shared read-only library: return an actionable error rather than changing model paths or permissions.

Core added a models-directory launch option. Test standard ComfyUI paths, `extra_model_paths.yaml`/shared directories, and Stability Matrix layouts. No Stability Matrix-specific path should be a requirement for model, VAE, CLIP, LoRA, or Ultralytics discovery. [Models directory flag](https://github.com/Comfy-Org/ComfyUI/pull/9113)

### 6.4 Runtime and governance

Upstream raised supported PyTorch to 2.7 in v0.32.0; its requirements file still lists unversioned `torch`, so dependency resolution alone does not establish a supported runtime. `comfy-kitchen` moves from 0.2.16 to 0.2.39, `comfy-aimdo` from 0.4.10 to 0.5.6, and PyAV's floor from 16 to 17. Torchaudio was removed from core requirements. Python 3.10 received an approaching-EOL warning; that is not proof of a hard minimum-version removal. Do not uninstall dependencies required by other packs. [Torch support](https://github.com/Comfy-Org/ComfyUI/pull/15413), [torchaudio removal](https://github.com/Comfy-Org/ComfyUI/pull/16457), [Python warning](https://github.com/Comfy-Org/ComfyUI/pull/15874)

Custom-node governance adds conditional policy-based loading/digest restrictions. It does not disable every custom pack by default: the tagged implementation has optional governance and accepts packs without a policy. Test packaging and symlink-based development installs separately under a configured policy. Do not bypass host policy. [Governance change](https://github.com/Comfy-Org/ComfyUI/pull/16167), [tagged policy implementation](https://github.com/Comfy-Org/ComfyUI/blob/v0.42.1/app/governance.py)

Core introduced `--offline` and `--disable-partner-nodes`, deprecating the older API-node flag. These are not evidence that arbitrary custom-node HTTP requests are automatically blocked. Bubba's external upload/webhook features should remain explicit opt-in and describe their network behavior. [Offline/partner flags](https://github.com/Comfy-Org/ComfyUI/pull/16672)

## 7. Release-by-release coverage

This ledger selects changes relevant to this pack; it intentionally omits most hosted partner-model additions and unrelated media features. Each version links to its official release notes.

| Release | Important changes for Bubba |
|---|---|
| [0.28.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.28.0) | Security/path hardening; models-directory flag; dynamic memory and reload fixes; SeedVR2; embedding/tokenizer fixes; text overlay; cached job-result behavior |
| [0.29.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.29.0) | Anima performance/control improvements; JoyImageEdit and MageFlow; latent-upscaler fixes; frontend 1.47 series |
| [0.29.2](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.29.2) | Sparse release notes; intervening comparison includes user.css/SVG-preview fixes, frontend 1.47.11, and MiniMax H3 work |
| [0.30.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.30.0) | RAM pinning and cleanup; MiniMax H3; nested latent previews/audio decoding; additional path checks; internal logging module rename |
| [0.31.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.31.0) | Combo validation hardening; noise-mask/audio/cache fixes; res_multistep noise behavior; W4A8 changes |
| [0.32.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.32.0) | Torch 2.7 support floor; low-VRAM upscale and tiled nested VAE fixes; ER-SDE; tokenizer cleanup; attention backend changes |
| [0.33.1](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.33.1) | KSamplerAdvanced nested no-noise fix; Anima tuning; Unicode previews; WSL dynamic VRAM; MiniMax music/CUDA-graph work |
| [0.34.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.34.0) | Stable Compare Image UI; MiniMax conventional single-image latent support; per-token masks; Windows/ROCm memory work; Python 3.10 warning |
| [0.35.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.35.0) | Compiler integration; CFG++ sampler; additional H3 LoRA formats; SenseNova; AVIF/color/alpha improvements; resolution preview widget |
| [0.36.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.36.0) | Generic loops and heterogeneous lists; asset record/content split; linear color-space support; cache sizing resilience |
| [0.37.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.37.0) | Fast-disk detection; GPU text-encoder default with dynamic VRAM; Qwen Image 2.1; changed core empty-latent defaults |
| [0.38.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.38.0) | Fast-disk loaders; per-layer attention configuration; Ming Image; RGBA upscale/Qwen fixes; W6A8; HDR transfer functions; torchaudio dependency removed |
| [0.39.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.39.0) | DynamicGroup introduction; half-float EXR; offline/partner flags; integrated-GPU pinning fix; asset scan/upload changes |
| [0.40.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.40.0) | DynamicGroup made internal; dynamic/lazy validation fixes; LoRA stacks; governance; assets enablement/export; attention-aware LoRA fixes; frontend 1.55.17 |
| [0.41.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.41.0) | FLUX.3; ReferenceMultiLatent and latent geometry; H3 LightVAE; SDR-to-HDR; LoRA stack disable reverted |
| [0.42.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.42.0) | MOSS Image; Qwen speed/embedding work; quantization documentation; CPU quantization restrictions; kitchen 0.2.39; frontend 1.55.18 |
| [0.42.1](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.42.1) | MOSS template crash fixes; preferred stable validation target over 0.42.0 |

## 8. Proposed implementation and verification order

These are follow-up tasks, **not completed work**. Preserve the repository's existing uncommitted changes. Do not reinterpret this review as authorization to implement optional features automatically.

### Phase A — Establish an honest support baseline

- Add a required pinned v0.42.1 CI lane alongside the declared minimum supported release. Keep master as early warning, not a substitute for stable testing.
- Reconcile registry/schema fixtures and stale `assert len(nodes) == 37` checks against the actual intended node set. Current in-progress additions make this existing bookkeeping drift; it is not caused by upstream.
- Record Python, Torch, frontend, and optional runtime dependencies in test evidence.
- Add browser fixtures covering the custom UI and the reported pipe-validation graph.

Exit: registration and real prompt validation pass on both support endpoints; browser tests run against the matched frontend; no unsupported “fully compatible” claim based only on syntax checks.

### Phase B — Correct loader capability drift

- Replace duplicated CLIP choices with the appropriate installed core contract.
- Test component overrides before/after Model Compare Loader, None branches, inherited pipe state, and custom model menus.
- Add model-family latent/encoding/sampling smoke coverage and explicit unsupported-family errors where necessary.
- Reassess the dead-model cache workaround using a reproducible case.

Exit: existing Anima/Qwen/standard checkpoint workflows work unchanged; new capabilities are exposed only where the complete workflow supports them; repeated comparison is memory-safe on a documented test machine.

### Phase C — Protect artifacts and metadata

- Define merge-format support and reject incompatible quantized inputs.
- Validate save/reload tensor/configuration fidelity and PNG metadata settings.
- Test assets on/off, custom path routes, shared/read-only models, and ordinary non-Stability-Matrix installs.
- Document SDR/alpha/batch semantics rather than promising HDR preservation.

Exit: no silent unsupported merge, no unintended metadata loss, clear path errors, and saved artifacts can be reloaded through supported core paths.

### Phase D — Evaluate optional simplifications

- Prototype the public comparison widget against current UI requirements.
- Evaluate native LoRA-stack interoperability and loop execution without changing established socket contracts.
- Adopt a new widget or media capability only with a concrete user-facing benefit and a tested minimum version.
- Remove superseded custom implementation only after equivalent behavior is verified.

Exit: accepted optional work has regression evidence; declined/deferred features have a reason. Matching every upstream feature is not a completion requirement for a focused image-workflow node pack.

## 9. Evidence and limitations

This review used official release entries, relevant upstream PRs, tagged v0.27.0/v0.42.1 source, and Bubba source inspection. Release-wide dependency comparisons come from the tagged requirements files, not assumptions about the user's installed environment. The working tree contains ongoing changes, including new nodes, so its inventory can change independently of this review.

No ComfyUI upgrade, dependency installation, GPU generation, browser workflow execution, or full compatibility test run was performed for this document. Findings explicitly distinguish confirmed source-level drift from risks requiring execution. Historical test counts in the earlier modernization document do not certify v0.42.1.

The next useful deliverable is the Phase A/B compatibility evidence and loader correction—not another wholesale V3 migration.
