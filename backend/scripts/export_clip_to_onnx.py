"""Build-time script: exports OpenCLIP ViT-B/32 (laion2b_s34b_b79k) to two
ONNX graphs (image encoder, text encoder) for portable ONNX Runtime inference.

This script requires torch + open_clip_torch (build-time-only deps, per the
plan's M1 note -- never bundled into the frozen sidecar). Run once, commit the
resulting .onnx files under backend/models/.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import open_clip
import torch

MODEL_NAME = "ViT-B-32"
PRETRAINED = "laion2b_s34b_b79k"


class ImageEncoder(torch.nn.Module):
    def __init__(self, clip_model):
        super().__init__()
        self.visual = clip_model.visual

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        features = self.visual(pixel_values)
        return features / features.norm(dim=-1, keepdim=True)


class TextEncoder(torch.nn.Module):
    def __init__(self, clip_model):
        super().__init__()
        self.model = clip_model

    def forward(self, token_ids: torch.Tensor) -> torch.Tensor:
        features = self.model.encode_text(token_ids)
        return features / features.norm(dim=-1, keepdim=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(Path(__file__).resolve().parent.parent / "models"))
    parser.add_argument("--only", choices=["image", "text", "both"], default="both")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading {MODEL_NAME} ({PRETRAINED}) ...")
    model, _, _ = open_clip.create_model_and_transforms(MODEL_NAME, pretrained=PRETRAINED)
    model.eval()

    image_size = model.visual.image_size
    if isinstance(image_size, (tuple, list)):
        image_size = image_size[0]
    print(f"Image input size: {image_size}")

    if args.only in ("image", "both"):
        dummy_image = torch.randn(1, 3, image_size, image_size)
        image_encoder = ImageEncoder(model)
        image_path = out_dir / "clip_image_encoder.onnx"
        # NOTE on DirectML: this graph's ~109 Reshape nodes (ViT patch-embed
        # / attention reshapes) fail on the DmlExecutionProvider ("the
        # parameter is incorrect", MLOperatorAuthorImpl.cpp) regardless of
        # opset version (17 vs 18), static vs dynamic batch axis, or running
        # onnx-simplifier to fully constant-fold every reshape target shape
        # -- all tried and all hit the identical failure at the identical
        # source line across two onnxruntime-directml versions (1.20.1,
        # 1.24.4). This looks like a genuine upstream DirectML EP kernel
        # limitation with this ViT architecture, not something fixable from
        # the export side. ClipEngine._run_with_fallback() in clip_model.py
        # is the actual mitigation: it catches the failure at first
        # inference and transparently drops that one session to CPU, so GPU
        # mode still works (crash-free), just without image-encoder
        # acceleration, until/unless a future onnxruntime-directml release
        # fixes this upstream.
        torch.onnx.export(
            image_encoder,
            dummy_image,
            str(image_path),
            input_names=["pixel_values"],
            output_names=["image_embedding"],
            dynamic_axes={"pixel_values": {0: "batch"}, "image_embedding": {0: "batch"}},
            opset_version=17,
        )
        print(f"Wrote {image_path}")

    if args.only in ("text", "both"):
        tokenizer = open_clip.get_tokenizer(MODEL_NAME)
        dummy_text = tokenizer(["a photo of a cat"])
        text_encoder = TextEncoder(model)
        text_path = out_dir / "clip_text_encoder.onnx"
        torch.onnx.export(
            text_encoder,
            dummy_text,
            str(text_path),
            input_names=["token_ids"],
            output_names=["text_embedding"],
            dynamic_axes={"token_ids": {0: "batch"}, "text_embedding": {0: "batch"}},
            opset_version=17,
        )
        print(f"Wrote {text_path}")
    print("Done. Verify with scripts/verify_onnx_export.py")


if __name__ == "__main__":
    main()
