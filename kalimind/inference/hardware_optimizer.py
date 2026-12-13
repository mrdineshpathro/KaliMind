"""Memory-aware inference profiles for low-spec and GPU systems."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional

from kalimind.system.hardware import collect


@dataclass
class HardwareProfile:
    ram_gb: float = 0.0
    vram_gb: Optional[float] = None
    cpu_cores: int = 0
    gpu_vendor: str = "unknown"
    gpu_name: str = ""
    profile: str = "balanced"
    recommended_params_b: float = 7.0
    recommended_context: int = 4096
    cpu_threads: int = 4
    quantization: str = "Q4_K_M"
    notes: Optional[List[str]] = None

    def __post_init__(self) -> None:
        if self.notes is None:
            self.notes = []

    def to_dict(self) -> dict[str, Any]:
        return {
            "ram_gb": round(self.ram_gb, 2),
            "vram_gb": round(self.vram_gb, 2) if self.vram_gb else None,
            "cpu_cores": self.cpu_cores,
            "gpu_vendor": self.gpu_vendor,
            "gpu_name": self.gpu_name,
            "profile": self.profile,
            "recommended_params_b": self.recommended_params_b,
            "recommended_context": self.recommended_context,
            "cpu_threads": self.cpu_threads,
            "quantization": self.quantization,
            "notes": list(self.notes or []),
        }


def detect_hardware(info: Optional[Any] = None) -> HardwareProfile:
    if info is None:
        info = collect()
    ram_gb = info.memory.total_bytes / (1024 ** 3)
    vram_gb = None
    if info.gpu.memory_total_bytes:
        vram_gb = info.gpu.memory_total_bytes / (1024 ** 3)
    cores = max(1, getattr(info.cpu, "cores", 1) or 1)
    vendor = getattr(info.gpu, "vendor", "unknown")
    if ram_gb < 8:
        profile = "low_spec"
        params = 3.0
        context = 2048
        threads = max(1, min(2, cores))
        quantization = "Q4_K_M"
        notes = ["Low-memory profile: prefer 1B-3B quantized models.", "Avoid loading multiple models at once."]
    elif ram_gb >= 32 or (vram_gb or 0) >= 8:
        profile = "performance"
        params = 13.0
        context = 8192
        threads = max(1, min(8, cores))
        quantization = "Q8_0"
        notes = ["Performance profile: larger quantized models are feasible."]
    else:
        profile = "balanced"
        params = 7.0
        context = 4096
        threads = max(1, min(4, cores))
        quantization = "Q5_K_M"
        notes = ["Balanced profile: prefer 7B-class quantized models."]
    if vram_gb is not None and vram_gb < 4:
        notes.append(f"GPU VRAM is low ({vram_gb:.1f} GiB); CPU fallback may be required.")
    if vendor == "intel":
        notes.append("Intel integrated graphics detected; GPU acceleration is limited.")
    if vendor == "nvidia" and vram_gb is not None and vram_gb < 6:
        notes.append("Partial GPU offload may be needed for larger models.")
    return HardwareProfile(
        ram_gb=round(ram_gb, 2),
        vram_gb=round(vram_gb, 2) if vram_gb else None,
        cpu_cores=cores,
        gpu_vendor=vendor,
        gpu_name=getattr(info.gpu, "name", ""),
        profile=profile,
        recommended_params_b=params,
        recommended_context=context,
        cpu_threads=threads,
        quantization=quantization,
        notes=notes,
    )


def estimate_model_bytes(params_billions: float, bits_per_weight: float = 4.5) -> int:
    """Estimate resident model size in bytes (weights only)."""

    return int(params_billions * 1_000_000_000 * bits_per_weight / 8.0)


def kv_cache_bytes(context_length: int, params_billions: float) -> int:
    """Rough KV-cache estimate; deliberately conservative."""

    layers = max(8, int(params_billions * 8))
    heads = 32
    head_dim = max(16, int(params_billions * 32))
    return int(context_length * layers * heads * head_dim * 2 * 2 * 2)


def fits_memory(model_bytes: int, profile: HardwareProfile, *, headroom: float = 0.6) -> bool:
    available = (profile.ram_gb * 1024 ** 3) * headroom
    if profile.vram_gb and profile.gpu_vendor == "nvidia":
        available = max(available, profile.vram_gb * 1024 ** 3 * headroom)
    return model_bytes <= available


def recommend_models(models: List[Any], profile: HardwareProfile) -> List[Any]:
    """Sort candidate models by suitability for this profile."""

    def key(model):
        size = model.size_bytes if model.size_bytes is not None else 10 ** 12
        params = _parse_params(model)
        suitability = abs(params - profile.recommended_params_b) if params else 0.0
        memory_ok = 0 if fits_memory(size, profile) else 1
        return (memory_ok, suitability, size)

    return sorted(models, key=key)


def _parse_params(model: Any) -> Optional[float]:
    info = getattr(model, "model_info", None)
    if callable(info):
        try:
            raw = str(info() or "")
        except Exception:
            raw = ""
        match = re.search(r"(\d+(?:\.\d+)?)\s*[Bb]", raw)
        if match:
            return float(match.group(1))
    match = re.search(r"(\d+(?:\.\d+)?)\s*[Bb]", getattr(model, "name", "") or "")
    return float(match.group(1)) if match else None


import re  # noqa: E402 - used by _parse_params
