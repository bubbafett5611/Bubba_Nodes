# Real frontend acceptance

UI testing is now assigned to the user. This checklist is retained for manual
acceptance only; do not run further browser automation for this task.

Use the isolated ComfyUI test server, never overwrite a user's working graph.
Run against Nodes 2.0: the public core comparison widget requires it. These are
real-browser acceptance cases, complementary to `node --test tests/*.test.cjs`;
they are not claimed as automated Playwright coverage.

| Case | Steps and expected result | Latest result |
|---|---|---|
| Model browser | Create Model Compare Loader; Browse model_1; search an installed checkpoint; select; native combo value updates | Passed |
| LoRA browser | Create LoRA Stack; Browse lora_1_name; search/select; independent strength controls remain available | Passed |
| Manual seed | Click Manual Random Seed; queue twice; both output seeds equal chosen value | Passed; Nodes 2.0 control badge can remain stale until remount |
| Native compare | Import `examples/native_comparison.api.json`; Run; inspect A/B previews; save/reopen | Passed preview/reload and pointer-position response |
| HDR controls | Create Image Color Space; select HDR PQ destination; save and reload | Passed; selection retained |
| Pixel controls | Create Pixel Art Cleanup; increment scale to 2; decrement offset_x to -1; enable reduce_colors; select Auto grid; save | Passed control updates/save; other three pixel-node browser cases pending |
| Converted controls | Convert sampler widgets to inputs; connect Sampler Controls; execute and inspect resolved values | Backend typed fan-out passed; UI acceptance assigned to user |
| Native loop | Import seed/pixel examples; queue; inspect carried output and accumulation | Backend executed; remaining frontend progress inspection pending |

Test user graph names: `bubba_frontend_controls_smoke`,
`bubba_native_compare_smoke`, `bubba_hdr_controls_smoke`.
Screenshots live under `.test_tmp/`; no screenshots contain credentials.

Do not mark GPU/codec integration scripts as substitutes for these cases.
Do not change host network exposure or governance to make a browser test pass.
