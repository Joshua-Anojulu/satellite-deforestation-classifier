import time, timm, torch, torchvision
torch.manual_seed(0); x = torch.randn(64, 3, 224, 224)
def speed(step, least=12.0):
    step(); began, done = time.time(), 0
    while time.time() - began < least: step(); done += 64
    return done / (time.time() - began)
for name, build in [("dinov2 small", lambda: timm.create_model("vit_small_patch14_dinov2", img_size=224, num_classes=0)), ("dinov2 base", lambda: timm.create_model("vit_base_patch14_dinov2", img_size=224, num_classes=0)), ("resnet50", lambda: torchvision.models.resnet50())]:
    model = build().eval().to(memory_format=torch.channels_last)
    for half in (True, False):
        def look():
            with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16, enabled=half): model(x)
        print(f"SPEED {name:14s} bf16={half!s:5s} {speed(look):6.1f} images a second", flush=True)
