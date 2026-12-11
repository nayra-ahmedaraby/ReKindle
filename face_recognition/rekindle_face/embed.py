"""Embedding extraction. Every embedder returns L2-normalized float32 vectors,
so cosine similarity is just a dot product everywhere downstream."""
from __future__ import annotations

from typing import Protocol

import numpy as np


def l2_normalize(x: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), eps)


class Embedder(Protocol):
    model_version: str
    dim: int

    def embed(self, crops: np.ndarray) -> np.ndarray:
        """crops: (N, H, W, 3) uint8 RGB -> (N, dim) L2-normalized float32."""


class FaceNetEmbedder:
    """facenet-pytorch InceptionResnetV1 (512-d).

    pretrained: "vggface2" (usually stronger) or "casia-webface".
    Licensing note: check the dataset/weights license before shipping anything;
    VGGFace2 was withdrawn by its authors. Fine for a research baseline.
    """

    dim = 512

    def __init__(self, pretrained: str = "vggface2", device: str | None = None,
                 batch_size: int = 64, flip_tta: bool = False):
        import torch
        from facenet_pytorch import InceptionResnetV1

        self._torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = InceptionResnetV1(pretrained=pretrained).eval().to(self.device)
        self.batch_size = batch_size
        self.flip_tta = flip_tta
        self.model_version = f"facenet-{pretrained}" + ("-flip" if flip_tta else "")

    def _forward(self, x):
        with self._torch.no_grad():
            return self.model(x).cpu().numpy()

    def embed(self, crops: np.ndarray) -> np.ndarray:
        torch = self._torch
        outs = []
        for i in range(0, len(crops), self.batch_size):
            x = torch.from_numpy(crops[i:i + self.batch_size]).permute(0, 3, 1, 2).float()
            x = ((x - 127.5) / 128.0).to(self.device)  # facenet fixed standardization
            e = self._forward(x)
            if self.flip_tta:
                e = l2_normalize(e) + l2_normalize(self._forward(torch.flip(x, dims=[3])))
            outs.append(e)
        return l2_normalize(np.concatenate(outs)) if outs else np.zeros((0, self.dim), np.float32)

class ArcFaceEmbedder:
    """ArcFace-style ONNX model (iResNet / MobileFaceNet), 512-d, via onnxruntime.

    Expects landmark-ALIGNED 112x112 RGB crops: wrap the detector in AlignedDetector.
    Preprocessing (InsightFace convention): RGB, (x - 127.5) / 127.5, NCHW.

    Weights (not bundled; check the licence, InsightFace's released models are
    non-commercial research only): download buffalo_l.zip / buffalo_s.zip from
    https://github.com/deepinsight/insightface/releases/tag/v0.7 and unzip, then pass
      w600k_r50.onnx   ResNet-50 on WebFace600K  (accuracy reference)
      w600k_mbf.onnx   MobileFaceNet             (small enough to consider for the browser)

    `session` can be injected (any object with get_inputs()/run()) for testing.
    """

    def __init__(self, model_path: str | None = None, flip_tta: bool = False, batch_size: int = 32,
                 providers: list[str] | None = None, session=None):
        from pathlib import Path

        if session is None:
            import onnxruntime as ort

            avail = ort.get_available_providers()
            providers = providers or [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in avail]
            session = ort.InferenceSession(model_path, providers=providers)
        self.session = session
        inp = session.get_inputs()[0]
        self.input_name = inp.name
        self._fixed_batch = isinstance(inp.shape[0], int)   # some exports are batch-1 only
        out_dim = session.get_outputs()[0].shape[-1] if hasattr(session, "get_outputs") else None
        self.dim = out_dim if isinstance(out_dim, int) else 512
        self.batch_size, self.flip_tta = batch_size, flip_tta
        stem = Path(model_path).stem if model_path else "injected"
        self.model_version = f"arcface-{stem}" + ("-flip" if flip_tta else "")

    def _forward(self, x: np.ndarray) -> np.ndarray:
        if self._fixed_batch:
            return np.concatenate([self.session.run(None, {self.input_name: x[i:i + 1]})[0]
                                   for i in range(len(x))])
        return self.session.run(None, {self.input_name: x})[0]

    def embed(self, crops: np.ndarray) -> np.ndarray:
        if len(crops) == 0:
            return np.zeros((0, self.dim), np.float32)
        if crops.shape[1:3] != (112, 112):
            raise ValueError(f"expected aligned 112x112 crops, got {crops.shape[1:3]}; "
                             "wrap the detector in AlignedDetector")
        outs = []
        for i in range(0, len(crops), self.batch_size):
            x = ((crops[i:i + self.batch_size].astype(np.float32) - 127.5) / 127.5).transpose(0, 3, 1, 2)
            x = np.ascontiguousarray(x)
            e = self._forward(x)
            if self.flip_tta:
                e = l2_normalize(e) + l2_normalize(self._forward(np.ascontiguousarray(x[:, :, :, ::-1])))
            outs.append(e)
        return l2_normalize(np.concatenate(outs))
