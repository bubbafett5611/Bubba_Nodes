"""Reproduce the stale weak-reference cache condition using real core classes."""

import gc
import os
import sys
import weakref
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("COMFY_ROOT", str(ROOT.parents[1])))
sys.argv = [sys.argv[0], "--cpu"]

import torch
from comfy import model_management
from comfy.model_patcher import ModelPatcher

model = torch.nn.Linear(2, 2)
patcher = ModelPatcher(model, torch.device("cpu"), torch.device("cpu"))
entry = model_management.LoadedModel(patcher)
entry.real_model = weakref.ref(model)
del patcher
gc.collect()
assert entry.model is None and entry.is_dead()
assert not model_management.current_loaded_models
model_management.current_loaded_models.append(entry)
try:
    model_management.free_memory(1, None)
    assert entry.model is None
    print("PASS real-core free_memory safely skips dead model patchers; no Bubba repair required")
finally:
    model_management.current_loaded_models.clear()
