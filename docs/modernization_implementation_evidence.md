# v0.42.1 implementation evidence

Code implementation and available automated checks are complete for this handoff.
UI acceptance is left to the user by explicit request; no further browser
automation is part of this work. Historical workflow compatibility is intentionally unsupported;
historical saved-data compatibility remains required. Existing user changes are
preserved. A passing unit suite does not certify GPU or browser behavior.

| Plan section | Status | Evidence / remaining checks |
|---|---|---|
| A: baseline and contracts | Implemented | Minimum 0.42.1; isolated registration validates all 47 native schemas; canonical media-order tests and consistent image/latent inputs; current schema snapshot; pinned CI + informational master lane |
| B: loaders and generation | Implemented; available models verified | Core-derived choices; conditioning invalidation; architecture-aware latent creation; real GPU checkpoint switching, comparison branches, component overrides and Anima pass; dead-cache repair removed |
| C: checkpoints and artifacts | Implemented; broader path acceptance open | Float checkpoint merge/save/reload passes; quantization/layout/configuration guards; final-byte PNG metadata; enabled/disabled asset indexing passes; preview containment and safe replacement |
| D: native UI and LoRAs | Implemented; browser acceptance ongoing | Native comparison displays and newly saved graph reloads; Nodes 2.0 required; real native/Bubba LoRA patch interoperability passes, explicit sheet batch index |
| E: HDR path | Implemented; automated checks passed | Color-space node; PNG8/16, EXR16/32, AVIF8/10 round trips; straight alpha/masks, metadata policy, HLG/PQ signaling and RGB16 animation pass |
| F: pixel art | Implemented and checked | Finite SDR validation, integer controls, fractional palette rejection, exact alpha/visibility, custom-mask validation, state invalidation; all palette sizes, bounded batch performance, visually inspected fixture sheet |
| G: loops and frontend | Code complete; UI acceptance handed to user | Seed/pixel accumulation, cache reuse, cancellation and typed fan-out pass; UI testing delegated to user; LAN coverage unavailable |

Baseline before implementation: 250 unit tests passed with a writable temporary
directory, including 33 pixel-art tests. No GPU/browser acceptance claim is made.

## Executed checks (automated handoff; not blanket UI/model-family certification)

### Follow-up: restore custom interactions

The separate Browse-button approach did not preserve the requested interaction
and is superseded. Model/LoRA/latent selectors now route Nodes 2.0 field clicks,
chevrons and keyboard activation to the existing custom menu builders; the
original canvas-menu observer remains. No Browse widgets are added.

Prompt autocomplete again binds canvas `inputEl` textareas and attaches the same
engine to Nodes 2.0 textareas on focus, including remounts. Per-field opt-out,
group selection, read-only exclusion and duplicate prevention are preserved.
Eleven JavaScript behavior tests pass, including selector routing and autocomplete
bindings. These changes have not been browser-tested, as requested by the user.

### Previous backend/integration checks

- Unit suite: 293 passed, one real-symlink test skipped because Windows denies
  symlink creation (WinError 1314). A skip is not a successful containment test.
- Ruff: `src tests integration` passed at the same checkpoint.
- Final automated pass also reran all frontend syntax checks, three JavaScript
  behavior tests, real registration, image IO, assets, dead-cache reproduction,
  all pixel palette sizes/performance, governance, and backend graph integration.
  Commands and fixture requirements are documented in `integration/README.md`.
- Real registration: 47 nodes registered and schema-validated without unit mocks.
- Real codecs: PNG8 max error 0.00391647; PNG16 0.0000152439;
  EXR half 0.00097537; EXR float32 exact in the test ramp.
- PNG16 and EXR32 straight RGB/alpha round trips passed, including inverted MASK.
- Global disable-metadata suppresses both PNG fields and EXR sidecars.
- AVIF 8/10-bit still-image and metadata round trips pass (lossy tolerance 0.03).
- Assets-enabled core registration records the final file size and modification
  time without changing bytes, for both normal and raw-A1111 PNG saves. Disabled
  registration is a no-op. The database is isolated in memory.
- Full Counterfeit V3 float checkpoint self-merge/save/reload passes byte-for-byte
  tensor and metadata fidelity and core MODEL/CLIP/VAE reconstruction. Output is
  `.test_tmp/checkpoint_roundtrip/float_smoke.safetensors`, not the model library.
  Ordinary VAE `post_quant_conv` weights are accepted. An identical scalar
  `model_ema.num_updates` is carried without interpolation, including nonfinite
  values found in fp16 exports; nonfinite model weights still reject merging.
- Pixel algorithms: all palette sizes 1-256 pass output-membership checks;
  2x512x512 mapping at 256 colors took 2.72s with 31.8 MiB tracked allocation
  peak. `.test_tmp/pixel_art_visual.png` was visually inspected.
- JavaScript behavior tests pass for manual seed controls on both Seed Control
  and KSampler, including bounds, control-after-generate, nonserialized button,
  duplicate prevention, and autoqueue opt-in setting; Immich test also passes.
- Raw A1111 `parameters`, Bubba metadata, and sRGB/linear conversion passed.
- `integration/check_dead_cache.py`: real LoadedModel with an expired patcher
  weakref survives core free_memory without exception. Core warns about the
  retained underlying model, as expected. Private cache mutation is removed.
- `integration/check_graphs.py`: native loop seeds 42/43/44 and three accumulated
  pixel images passed on the isolated CPU test server (assets disabled).
- `integration/check_generation.py`: real low-VRAM GPU execution passed for
  Counterfeit V3 and ToonYou SD1.5 checkpoints, then NovaAnime Anima with
  qwen_3_06b_base text encoder on CPU and qwen_image_vae. Each used seed 42,
  two Euler/simple steps at 256x256. No assets downloaded.
- Real browser: stale deleted comparison-script import found and removed;
  native A/B preview renders under Nodes 2.0; saved comparison graph reloads.
  Legacy canvas renderer explicitly does not support this core widget. The
  installed core comparison widget follows pointer hover, not divider dragging;
  dragging the node is not a comparison-widget failure.
- Real browser: explicit model and LoRA Browse buttons select values successfully
  in Nodes 2.0 using the existing hierarchical browser. Legacy canvas menus remain
  available. Correct native widget update arguments are covered by seed UI tests.
- Manual Random Seed changes the seed; two subsequent real queued executions
  retained the chosen seed after switching the underlying control to fixed.
- Real CPU/core LoRA test: native/Bubba/native chaining produces identical patch
  tensors, adapter contents and independent strengths; model-only and CLIP-only
  results match corresponding native calls. Disabled/missing and zero-strength
  slots do not load; ordered Bubba provenance and source immutability pass. Native
  loader provenance is not invented for operations performed outside Bubba.
- Real low-VRAM GPU comparison matrix: 1, 2, 3 and 4 selected slots, including
  None gaps, independently cloned incoming latents and each active branch's
  encoding/sampling/decoding pass. Uses two installed SD1.5 checkpoints repeated
  across slots, not four distinct architectures.
- Explicit linear/HLG, PQ, LogC3 and ACEScct color conversion round trips pass.
  A two-frame RGB16 APNG precision fixture passes; the integer decode path now
  preserves every decoded frame instead of dropping all but the first.
- Preview routes now validate sidecar/preview containment as well as model
  containment. Malformed JSON and NaN/Infinity ID sidecars are safely ignored.
- Real Windows read-only preview replacement rejects the write, preserves original
  bytes and cleans temporary files. This does not certify every shared-library ACL.
- `integration/check_governance.py`: isolated source-only packaging passes normal
  admission, allowlist denial, matching-digest admission and explicit blocklist
  rejection. No running host policy is modified. Added to the CPU CI lane.
- AVIF HLG/PQ files retain 10-bit YUV420, BT.2020 primaries/matrix and transfer
  codes 18/16 respectively; core decode and Bubba metadata recovery pass.
- Real browser: newly created HDR PQ selection survives save/reload; Pixel Art
  Cleanup scale, negative offset, palette toggle and Auto grid controls update
  correctly and save. Remaining browser cases are in `integration/browser_acceptance.md`.

## Necessary integration boundaries and known limitations

- Core's PNG metadata interface JSON-encodes every value. A1111 requires raw
  `parameters` text, so the A1111 PNG branch uses core encoding and inserts final
  text chunks before the first write. It does not rewrite an indexed file.
- Core's generic PNG16 decoding lost several integer codes in the ramp test.
  A narrow integer PyAV PNG16 decode avoids that precision loss. Other image
  formats use the installed core decoder; the obsolete copied PIL decoder is removed.
- Core's SVT-AV1 path does not support alpha; RGBA AVIF is rejected before write.
- No local Qwen Image diffusion-model fixture was advertised by core. Qwen Image
  generation remains unverified; an Anima test using its VAE is not a substitute.
- Unsupported quantized merges/saves are rejected; no quantized round-trip
  fidelity claim is made. Configuration metadata differences reject merging.
- Test server uses separate user/output/input/temp folders under `.test_tmp`.
  The user's normal ComfyUI server was not restarted or reconfigured.
- Native-loop runs with 10,000 as the upper iteration bound fail before body
  execution in core `comfy_execution/caching.py:get_ordered_ancestry_internal`
  with `RecursionError`, with cache_iterations both true and false. A 100-iteration
  loop supports targeted cancellation, and the three-iteration examples pass
  accumulation and repeated-cache checks. No core recursion-limit patch is added.
- Nodes 2.0 `WidgetWithControl.vue` initializes a local control-mode ref but does
  not synchronize external changes into that ref. Consequently Manual Random Seed
  sets the real control to fixed and execution is correct, but its displayed badge
  can remain Randomize until remount. Reopening displays Fixed. No private Vue
  store dependency is introduced to work around this upstream display defect.

## User UI acceptance and unavailable coverage (not counted as passing)

- UI acceptance is now owned by the user, including converted controls and the
  remaining pixel-node interactions. Native comparison pointer-position response
  was verified before browser automation stopped. No more UI testing is required
  from the coding agent under the revised scope.
- Real comparison shared CLIP/VAE and a post-loader per-branch CLIP override
  pass encoding/sampling/decoding; sibling conditioning remains unchanged and the
  overridden branch invalidates conditioning. Anima pre-loader overrides also passed.
- Sampler fan-out integration passes all five linked INT/FLOAT/COMBO values;
  native seed/pixel loops, repeat-cache behavior and targeted cancellation pass.
- Qwen Image generation lacks a local diffusion-model fixture; no download made.
- Trusted-LAN access, shared-library ACLs and real filesystem symlink scenarios
  remain unverified. Host denies symlink creation; no privilege changes were made.
  Conditional policy checks and Windows read-only preview preservation passed.

## Update-review disposition index

| Review section | Implementation/evidence |
|---|---|
| 2.1 public V3 | Native node files, direct public IO/UI, real registry validation |
| 2.2 compatibility | Superseded workflow preservation with explicit break; historical metadata fixtures retained |
| 3.1 loader choices | Installed-core CLIP/dtype contracts, custom selector browser checks |
| 3.2 architecture support | Architecture-derived latent shape; real SD1.5/Anima; Qwen fixture unavailable |
| 3.3 encoding | Contextual encoding errors, explicit empty-text behavior, real encode/sample checks |
| 4.1 memory | Dead-cache reproduction; removed private cache repair; repeated low-VRAM switching |
| 4.2 checkpoint safety | Pre-write tensor/configuration/quantization guards; full float checkpoint round trip |
| 4.3 sampler/decode | Core sampler lists/call, real generation, native-loop cancellation; model-family coverage bounded above |
| 5.1 LoRA | Real native/Bubba patch equivalence; six ordered slots; no invented stack socket |
| 5.2 comparison | Core preview/widget, obsolete transport removed; Nodes 2.0 required |
| 5.3 HDR | Color conversion, precision/alpha/metadata/animation and codec-signaling checks |
| 6.1 frontend | Fixed deleted import, native setter contract, independent Browse buttons; browser matrix still incomplete |
| 6.2 metadata/assets | Final bytes before indexing; assets on/off checks and historical data tests |
| 6.3 paths/deployment | Model/sidecar containment, malformed metadata, read-only preservation; LAN/symlink coverage limits above |
| 6.4 runtime/governance | v0.42.1 floor, stable/development CI, real isolated policy gate tests |
| Pixel Art Cleanup | Grid/borders/integer scaling, alpha and state contracts; visual fixture and browser controls |
| Palette Extract | Deterministic bounded shared palette, transparent exclusion, source pipe retained |
| Palette Apply | Membership, exact zero bypass, alpha/state preservation, all 256 palette sizes |
| Dither Pattern | Custom masks/tiling, explicit dither semantics, zero bypass, floating alpha |
