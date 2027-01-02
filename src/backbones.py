"""
The other way to build the classifier: a frozen network with one trained layer on top.

The classifier of the study is a ResNet50 whose 23 million weights were all trained on
EuroSAT. Issue 1 asks what happens with a backbone that learned from far more pictures and
stays as it is, such as DINOv2. Here nothing of the backbone is trained:

    picture -> frozen backbone -> features -> standardised -> one linear layer -> 10 classes

The standardising is a BatchNorm without weights. It holds the mean and the spread of every
feature over EuroSAT's training images. That is also where AdaBN takes hold: a vision
transformer has no BatchNorm of its own, so working out anew what is normal for a scene
can only happen here.

`resnet50_frozen` is there for comparison. It is the network that the study's classifier
started from, with the same ImageNet weights, before any training on EuroSAT. Without it
nobody could tell what comes from DINOv2 and what comes from leaving a backbone alone.
"""
import hashlib

import torch
from torch import nn

import config

# name here -> name in timm, which fetches the weights from Hugging Face
FROZEN = {
    "resnet50_frozen": "resnet50.tv2_in1k",                 # torchvision's IMAGENET1K_V2
    "dinov2_small": "vit_small_patch14_dinov2.lvd142m",     # 22 million weights, Apache 2.0
    "dinov2_base": "vit_base_patch14_dinov2.lvd142m",       # 86 million, Apache 2.0
}


# A frozen transformer gives the same features for the same pictures, and the study shows it every
# batch of a scene three times: as it comes, then twice for AdaBN. So it remembers them.
SEEN = {}


class Frozen(nn.Module):
    def __init__(self, name: str, pretrained: bool = True):
        import timm                      # only these need it, the ResNet50 of the study does without

        super().__init__()
        size = {} if name.startswith("resnet") else {"img_size": config.IMG_SIZE}
        self.body = timm.create_model(FROZEN[name], pretrained=pretrained, num_classes=0, **size)
        for weight in self.body.parameters():
            weight.requires_grad = False
        width = self.body.num_features * (1 if name.startswith("resnet") else 2)
        self.steady = not any(isinstance(part, nn.BatchNorm2d) for part in self.body.modules())
        self.name = name
        self.norm = nn.BatchNorm1d(width, affine=False)
        self.head = nn.Linear(width, config.NUM_CLASSES)

    def features(self, images: torch.Tensor) -> torch.Tensor:
        if not self.steady:                      # AdaBN changes a ResNet inside
            return self._look(images)
        batch = self.name, hashlib.sha1(images.cpu().numpy().tobytes()).digest()
        if batch not in SEEN:
            SEEN[batch] = self._look(images)
        return SEEN[batch]

    def _look(self, images: torch.Tensor) -> torch.Tensor:
        """ResNet50: the average over the picture, which is what its own last layer gets.
        DINOv2: its summary token next to the average over the patches, as in its own evaluation."""
        out = self.body.forward_features(images)
        if out.ndim == 4:
            return out.mean(dim=(2, 3))
        return torch.cat([out[:, 0], out[:, self.body.num_prefix_tokens:].mean(dim=1)], dim=1)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.features(images).float()
        with torch.autocast(images.device.type, enabled=False):      # the one layer is cheap, so it counts exactly
            return self.head(self.norm(features))


def checkpoint(name: str):
    """Where the trained part is kept: the study's ResNet50, or the one layer on a frozen backbone."""
    return config.BEST_CKPT if name == "resnet50" else config.OUTPUT_DIR / f"{name}_eurosat_probe.pt"


def load(name: str, device) -> nn.Module:
    """The trained classifier with this backbone, ready to classify."""
    path = checkpoint(name)
    if not path.exists():
        how = "python -m src.train" if name == "resnet50" else f"python -m src.probe {name}"
        raise FileNotFoundError(f"No checkpoint at {path}. Run `{how}` first.")
    saved = torch.load(path, map_location=device)
    if name == "resnet50":
        from src.model import build_model
        model = build_model()
        model.load_state_dict(saved["model_state"])
    else:
        model = Frozen(name)
        for part in ("norm", "head"):
            getattr(model, part).load_state_dict(saved[part])
    return model.to(device, memory_format=torch.channels_last).eval()     # twice as fast for a ResNet50 on a CPU
