import json

from src.bubba_nodes.nodes.load_image_with_metadata import BubbaLoadImageWithMetadata
from src.bubba_nodes.utils.generation_params import parse_a1111_parameters, parse_comfy_prompt

A1111 = (
    "1girl, smile\nstanding\n"
    "Negative prompt: bad hands\n"
    "Steps: 25, Sampler: euler, CFG scale: 6.5, Seed: 99, Model hash: abc, Model: base.safetensors, "
    'Size: 832x1216, VAE: ae.safetensors, Clip skip: 2, Lora hashes: "styleA: 0.8, styleB: 0.5"'
)


def test_parse_a1111_parameters():
    metadata = parse_a1111_parameters(A1111)
    assert metadata.positive_prompt == "1girl, smile\nstanding"
    assert metadata.negative_prompt == "bad hands"
    assert (metadata.steps, metadata.cfg, metadata.seed, metadata.sampler_name) == (25, 6.5, 99, "euler")
    assert (metadata.model_name, metadata.vae_name, metadata.clip_skip) == ("base.safetensors", "ae.safetensors", 2)
    assert (metadata.width, metadata.height) == (832, 1216)
    assert metadata.loras == ["styleA", "styleB"] and metadata.lora_strengths == [[0.8, 0.8], [0.5, 0.5]]


def test_parse_a1111_without_settings_line_is_all_prompt():
    metadata = parse_a1111_parameters("just a prompt")
    assert metadata.positive_prompt == "just a prompt" and metadata.steps == 0


def test_parse_comfy_prompt_graph():
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "cat"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry"}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 768}},
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": 7,
                "steps": 12,
                "cfg": 5,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1,
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
            },
        },
    }
    metadata = parse_comfy_prompt(json.dumps(graph))
    assert (metadata.positive_prompt, metadata.negative_prompt, metadata.model_name) == ("cat", "blurry", "m.safetensors")
    assert (metadata.seed, metadata.steps, metadata.width, metadata.height) == (7, 12, 512, 768)
    assert parse_comfy_prompt("not json") == parse_comfy_prompt(None)


def test_foreign_metadata_prefers_parameters_over_prompt():
    info = {"parameters": A1111, "prompt": "{}"}
    assert BubbaLoadImageWithMetadata._extract_foreign_metadata(info).seed == 99
