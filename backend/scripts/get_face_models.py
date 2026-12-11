"""Download the two face models into face_recognition/web/models.

    python -m scripts.get_face_models

They are not in the repository. The InsightFace weights (w600k_mbf.onnx) are for
non-commercial research only; BlazeFace is Apache-2.0. Run once; needs the internet.
"""
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

from app.config import settings

BLAZE_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)
BUFFALO_URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip"
SHA256 = {
    "blaze_face_short_range.tflite": "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f",
    "w600k_mbf.onnx": "9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f",
}


def _download(url: str) -> bytes:
    print(f"  downloading {url}")
    with urllib.request.urlopen(url, timeout=120) as response:
        total = int(response.headers.get("Content-Length") or 0)
        data = bytearray()
        while chunk := response.read(1 << 20):
            data += chunk
            if total:
                print(f"\r  {len(data) * 100 // total}%", end="", flush=True)
        print()
        return bytes(data)


def _ok(path: Path) -> bool:
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256[path.name]


def _save(path: Path, data: bytes) -> None:
    if hashlib.sha256(data).hexdigest() != SHA256[path.name]:
        raise SystemExit(f"{path.name}: the downloaded file is not the expected one; nothing was saved")
    path.write_bytes(data)
    print(f"  saved {path}")


def main() -> int:
    web = Path(settings.FACE_WEB_DIR)
    if not (web / "index.html").is_file():
        print(f"The face web app is not at {web} (set FACE_WEB_DIR in .env)")
        return 1
    models = web / "models"
    models.mkdir(exist_ok=True)

    blaze = models / "blaze_face_short_range.tflite"
    if _ok(blaze):
        print(f"{blaze.name}: already there")
    else:
        print(f"{blaze.name}:")
        _save(blaze, _download(BLAZE_URL))

    mbf = models / "w600k_mbf.onnx"
    if _ok(mbf):
        print(f"{mbf.name}: already there")
    else:
        print(f"{mbf.name} (inside buffalo_s.zip, about 120 MB; non-commercial research licence):")
        with zipfile.ZipFile(io.BytesIO(_download(BUFFALO_URL))) as archive:
            name = next(n for n in archive.namelist() if n.endswith("w600k_mbf.onnx"))
            _save(mbf, archive.read(name))

    if not (web / "vendor" / "ort").is_dir():
        print("\nThe runtime files (web/vendor) are missing too: in face_recognition/web run")
        print("  npm install")
        print("  node tools/vendor.mjs")
        return 1
    print("\nFace recognition is ready: restart nothing, just open /face/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
