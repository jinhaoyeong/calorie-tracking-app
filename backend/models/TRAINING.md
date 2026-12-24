# Training the scan classifier

The shipped `model.onnx` is MobileNetV3-Large with a 10-class head for the dishes marked
`"scan": true` in `data/malaysian_foods.json`.

## Data

Photos came from Wikimedia Commons categories for those dishes. Only files whose Commons
license was CC0, public domain, CC BY, CC BY-SA or GFDL were kept. After dropping non-food
and mislabeled frames, 318 photos remained.

A stratified held-out test set of 62 photos was split off first and never used for training
or checkpoint selection. The remaining 256 photos were the training pool. A 38-photo
validation slice of that pool was used only to choose the checkpoint for the shipped model;
the held-out 62 stayed unused until the final score.

The ten Commons photos from the earlier demo accuracy check were also kept out of training,
so the 80-image condition set stays comparable with the demo result of 9/80.

## Recipe

`backend/train_food_classifier.py` fine-tunes ImageNet MobileNetV3-Large:

1. Train the new 10-class head with the backbone frozen.
2. Unfreeze and fine-tune the full network.
3. Export logits to ONNX with the same 224×224 resize, ImageNet mean/std and NCHW layout
   that `OnnxClassifier` uses.

Augmentations include random crop, flip, rotation, perspective, colour jitter, blur and
erasing, so bright, dim, side-angle, close-crop, blur and occlusion photos are closer to
what the scanner sees.

## Reproduce

```bash
pip install torch torchvision onnx onnxscript
# Place class folders under backend/data/train and backend/data/test, then:
python backend/train_food_classifier.py
```

The script writes `backend/models/model.onnx` and `backend/models/model_config.json`.
