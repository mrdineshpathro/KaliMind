"""Model-info serialization tests."""

from __future__ import annotations

from kalimind.inference.base import ModelInfo


def test_model_info_round_trips_core_fields() -> None:
    model = ModelInfo(
        name="llama3:8b",
        backend="ollama",
        size_bytes=4_000_000_000,
        context_length=8192,
        family="llama",
        quantization="Q4_K_M",
    )
    payload = model.to_dict()
    assert payload["size_gb"] == 3.73
    assert payload["runnable"] is True
    assert payload["context_length"] == 8192
