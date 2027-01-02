"""Reproducibility, device selection, and small shared helpers."""
import random

import numpy as np
import torch


def set_seed(seed: int) -> None:
    """Seed Python, NumPy and PyTorch (CPU + CUDA) for reproducible runs.

    Note: full bit-for-bit determinism on GPU is not guaranteed for all cudnn
    kernels, but this removes run-to-run variance from data shuffling/splitting
    and weight init, which is what matters for a reproducible experiment.
    """
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def get_device() -> torch.device:
    """CUDA if there is a card for it, otherwise the processor."""
    if torch.cuda.is_available():
        return torch.device("cuda")
    print("No CUDA card, so the processor does it. Looking takes minutes, and training takes hours.")
    return torch.device("cpu")


def half_precision(device: torch.device):
    """Mixed precision wherever the hardware has it: on a CUDA card, and on a processor with
    instructions for bfloat16, where a ResNet50 then classifies about twice as fast."""
    able = getattr(torch.cpu, "get_capabilities", dict)()
    on_cpu = any(able.get(name) for name in ("avx512_bf16", "amx_bf16", "arm_bf16", "bf16"))
    return torch.autocast(device_type=device.type, enabled=device.type == "cuda" or (device.type == "cpu" and on_cpu))


def count_trainable_params(model: torch.nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
