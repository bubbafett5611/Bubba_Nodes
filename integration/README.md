# Automated checks (no browser required)

Run from the repository root using **ComfyUI's Python environment**. Set
`COMFY_ROOT` if core is not two directories above this repository.
Each script is a fresh process and does not import `tests/conftest.py` mocks.

```text
python -m pytest -q
python -m ruff check src tests integration
node --test tests/*.test.cjs
python integration/check_registration.py
python integration/check_image_io.py
python integration/check_assets.py
python integration/check_dead_cache.py
python integration/check_pixel_art.py
python integration/check_governance.py
```

`check_graphs.py --url http://127.0.0.1:8190` requires an isolated running
ComfyUI server with Bubba installed. It checks typed sampler fan-out, native
loop accumulation/cache behavior and cancellation of its own prompt only.
Use separate input/output/user/temp directories; never target someone else's
active generation server. It does not open or automate a browser.

Optional installed-model checks (explicit filenames, no downloads):

```text
python integration/check_generation.py --compare --checkpoint <checkpoint-a> --checkpoint <checkpoint-b>
python integration/check_generation.py --diffusion <model> --clip <encoder> --vae <vae> --clip-type <type>
python integration/check_lora.py --checkpoint <checkpoint> --lora <compatible-lora>
python integration/check_checkpoint.py --checkpoint <floating-point-checkpoint>
```

Generation uses low-VRAM GPU execution. LoRA checks use actual CPU-loaded core
MODEL/CLIP patchers and compare native adapter contents/strengths; they do not
claim visual LoRA quality. Checkpoint round trips write a full checkpoint under
`.test_tmp`, requiring corresponding free disk space. They do not delete models.

Outputs and visual fixtures are kept in `.test_tmp`. A Windows symlink test skips
when the host denies symlink creation; it must not be reported as passing.
Governance checks use an isolated source-only packaging copy and do not alter
the running host policy. UI acceptance is deliberately left to the user.
