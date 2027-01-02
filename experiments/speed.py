"""How fast is this machine for what the study needs? Random weights, so nothing is downloaded."""
import os
import platform
import time

import timm
import torch
import torchvision

print("machine", platform.machine(), "cores", os.cpu_count(), "torch", torch.__version__, "threads", torch.get_num_threads())
with open("/proc/cpuinfo") as f:
    names = {line.split(":", 1)[1].strip() for line in f if line.startswith(("model name", "CPU part", "Features", "flags"))}
for name in names:
    print("  ", " ".join(w for w in name.split() if not name.count(" ") > 20 or "bf16" in w or "avx512f" in w or "amx" in w or "sve" in w)[:300])


def speed(step, batch, at_least=20.0):
    step()                                   # the first one sets everything up
    began, done = time.time(), 0
    while time.time() - began < at_least:
        step()
        done += batch
    return done / (time.time() - began)


x = torch.randn(64, 3, 224, 224)
y = torch.randint(0, 10, (64,))
for name, build in [("resnet50", lambda: torchvision.models.resnet50()),
                    ("dinov2 small", lambda: timm.create_model("vit_small_patch14_dinov2", img_size=224, num_classes=0)),
                    ("dinov2 base", lambda: timm.create_model("vit_base_patch14_dinov2", img_size=224, num_classes=0))]:
    for last in (False, True):
        for half in (False, True):
            if last and name != "resnet50":
                continue
            torch.manual_seed(0)
            model = build().eval()
            layout = torch.channels_last if last else torch.contiguous_format
            model, data = model.to(memory_format=layout), x.to(memory_format=layout)

            def look():
                with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16, enabled=half):
                    model(data)
            print(f"{name:14s} looking   last={last!s:5s} bf16={half!s:5s} {speed(look, 64):6.1f} images a second", flush=True)
            if name != "resnet50":
                continue
            model.train()
            params = torch.optim.Adam(model.parameters(), lr=1e-4)

            def learn():
                params.zero_grad(set_to_none=True)
                with torch.autocast("cpu", dtype=torch.bfloat16, enabled=half):
                    loss = torch.nn.functional.cross_entropy(model(data), y)
                loss.backward()
                params.step()
            print(f"{name:14s} learning  last={last!s:5s} bf16={half!s:5s} {speed(learn, 64):6.1f} images a second", flush=True)
