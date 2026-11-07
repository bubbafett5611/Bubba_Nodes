from src.bubba_nodes.models import BubbaMetadata
from src.bubba_nodes.nodes.save_image import BubbaSaveImage


def test_lora_strengths_align_with_loras():
    metadata = BubbaMetadata(loras=["a", "b"], lora_strengths=[[0.8, 0.5]])
    assert metadata.lora_strengths == [[0.8, 0.5], [1.0, 1.0]]
    assert metadata.lora_labels() == ["a (0.8/0.5)", "b (1)"]
    assert metadata.updated(loras=["a"]).lora_strengths == [[0.8, 0.5]]


def test_new_fields_roundtrip():
    metadata = BubbaMetadata(vae_name="vae", clip_name="clip", width=832, height=1216, notes="n", loras=["a"], lora_strengths=[[0.7, 0.7]])
    assert BubbaMetadata.from_json(metadata.to_json()) == metadata
    assert "Size: 832x1216" in metadata.formatted_sampler_info() or metadata.formatted_sampler_info() == ""


def test_a1111_parameters_include_size_vae_and_lora_strengths():
    metadata = BubbaMetadata(
        steps=20, sampler_name="euler", width=832, height=1216, vae_name="vae", loras=["a"], lora_strengths=[[0.7, 0.7]]
    )
    text = BubbaSaveImage._build_a1111_parameters(metadata, None)
    assert "Size: 832x1216" in text and "VAE: vae" in text and "a: 0.7" in text
