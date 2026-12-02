"""Download the official model explicitly; no runtime network downloads."""

import hashlib
from pathlib import Path
import ssl
import urllib.request

import certifi

from segmentation import MODEL_PATH

MODEL_URL = (
    "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n-seg.pt"
)
MODEL_SHA256 = "55ed65c56c91713d23e8402371c6c49a6fd84f257f7dce452e8d70e41dcbe152"


def main():
    if MODEL_PATH.exists():
        if hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() != MODEL_SHA256:
            raise RuntimeError("Existing model checksum differs. It was not overwritten.")
        print(f"Already present: {MODEL_PATH}")
        print("SHA256:", hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest())
        return
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(MODEL_URL, timeout=60, context=context) as response:
        data = response.read(20_000_001)
    if len(data) > 20_000_000 or len(data) < 1_000_000 or data[:2] != b"PK":
        raise RuntimeError("Download was not the expected YOLO nano model archive.")
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise RuntimeError("Model checksum mismatch. Nothing was installed.")
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(str(MODEL_PATH) + ".part")
    temporary.write_bytes(data)
    temporary.replace(MODEL_PATH)
    print(f"Downloaded: {MODEL_PATH}")
    print("SHA256:", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
