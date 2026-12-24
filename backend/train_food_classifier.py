#!/usr/bin/env python3
"""Fine-tune MobileNetV3-Large on labeled Malaysian dish photos and export ONNX.

Expected layout:

    backend/data/train/<food_id>/*.jpg
    backend/data/test/<food_id>/*.jpg   # optional; used only for a final score

The export matches OnnxClassifier: 224x224, NCHW, ImageNet mean/std, logits.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

LABELS = [
    "nasi_lemak",
    "roti_canai",
    "chicken_rice",
    "char_kuey_teow",
    "mee_goreng_mamak",
    "nasi_goreng",
    "laksa",
    "satay",
    "rendang",
    "thosai",
]
MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]
BACKEND = Path(__file__).resolve().parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-dir", type=Path, default=BACKEND / "data" / "train")
    parser.add_argument("--test-dir", type=Path, default=BACKEND / "data" / "test")
    parser.add_argument("--out-dir", type=Path, default=BACKEND / "models")
    parser.add_argument("--epochs-head", type=int, default=6)
    parser.add_argument("--epochs-finetune", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=16)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    import torch
    from torch import nn
    from torch.utils.data import DataLoader
    from torchvision import datasets, models, transforms

    class RemappedFolder(datasets.ImageFolder):
        def __init__(self, root, transform):
            super().__init__(root, transform=transform)
            class_to_idx = {name: i for i, name in enumerate(LABELS)}
            if set(self.classes) != set(LABELS):
                raise SystemExit(f"unexpected classes in {root}: {self.classes}")
            remapped = [(path, class_to_idx[Path(path).parent.name]) for path, _ in self.samples]
            self.samples = remapped
            self.targets = [y for _, y in remapped]
            self.classes = LABELS
            self.class_to_idx = class_to_idx

    train_tf = transforms.Compose(
        [
            transforms.RandomResizedCrop(224, scale=(0.55, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.RandomApply([transforms.RandomRotation(18)], p=0.4),
            transforms.RandomApply([transforms.RandomPerspective(distortion_scale=0.25, p=1.0)], p=0.35),
            transforms.ColorJitter(brightness=0.45, contrast=0.35, saturation=0.25, hue=0.04),
            transforms.RandomApply([transforms.GaussianBlur(kernel_size=5, sigma=(0.4, 2.2))], p=0.25),
            transforms.ToTensor(),
            transforms.Normalize(MEAN, STD),
            transforms.RandomErasing(p=0.2, scale=(0.02, 0.18)),
        ]
    )
    eval_tf = transforms.Compose(
        [
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(MEAN, STD),
        ]
    )

    train_ds = RemappedFolder(args.train_dir, train_tf)
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=2)
    device = torch.device("cpu")
    weights = models.MobileNet_V3_Large_Weights.DEFAULT
    model = models.mobilenet_v3_large(weights=weights)
    model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(LABELS))
    model.to(device)
    criterion = nn.CrossEntropyLoss()

    def run_epoch(optimizer):
        model.train()
        seen = correct = 0
        for images, targets in train_loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad()
            logits = model(images)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
            seen += images.size(0)
            correct += int((logits.argmax(1) == targets).sum().item())
        return correct / max(seen, 1)

    for param in model.features.parameters():
        param.requires_grad = False
    optimizer = torch.optim.AdamW(filter(lambda p: p.requires_grad, model.parameters()), lr=1e-3, weight_decay=1e-4)
    for epoch in range(1, args.epochs_head + 1):
        acc = run_epoch(optimizer)
        print(f"head {epoch:02d} train_acc={acc:.3f}", flush=True)

    for param in model.features.parameters():
        param.requires_grad = True
    optimizer = torch.optim.AdamW(model.parameters(), lr=1.5e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(args.epochs_finetune, 1))
    for epoch in range(1, args.epochs_finetune + 1):
        acc = run_epoch(optimizer)
        scheduler.step()
        print(f"ft   {epoch:02d} train_acc={acc:.3f}", flush=True)

    if args.test_dir.exists():
        test_ds = RemappedFolder(args.test_dir, eval_tf)
        test_loader = DataLoader(test_ds, batch_size=args.batch_size, shuffle=False, num_workers=2)
        model.eval()
        correct = seen = 0
        with torch.no_grad():
            for images, targets in test_loader:
                pred = model(images.to(device)).argmax(1).cpu()
                correct += int((pred == targets).sum().item())
                seen += targets.size(0)
        print(f"held-out test {correct}/{seen} = {correct / max(seen, 1):.3f}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    model.eval()
    dummy = torch.randn(1, 3, 224, 224)
    onnx_path = args.out_dir / "model.onnx"
    torch.onnx.export(
        model,
        dummy,
        onnx_path,
        input_names=["input"],
        output_names=["logits"],
        dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    config = {
        "name": "MobileNetV3-Large Malaysian dishes",
        "architecture": "mobilenet_v3_large",
        "labels": LABELS,
        "input_size": 224,
        "layout": "NCHW",
        "scale": 255.0,
        "mean": MEAN,
        "std": STD,
        "output": "logits",
    }
    (args.out_dir / "model_config.json").write_text(json.dumps(config, indent=2) + "\n")
    print("exported", onnx_path)


if __name__ == "__main__":
    main()
