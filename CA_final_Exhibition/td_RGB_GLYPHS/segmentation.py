"""Original-color person segmentation and foreground-only RGB measurement."""

import os
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).parent
MODEL_PATH = ROOT / "models" / "yolo11n-seg.pt"
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".runtime" / "ultralytics"))
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".runtime" / "matplotlib"))
os.environ.setdefault("YOLO_AUTOINSTALL", "false")


def extract_person(rgb, confidence, threshold=0.65, min_fraction=0.01):
    """Return lossless straight-alpha pixels and normalized encoded-RGB averages."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("Expected an HxWx3 uint8 RGB frame.")
    if confidence.shape != rgb.shape[:2] or not np.isfinite(confidence).all():
        raise ValueError("Mask must be finite and match the RGB frame dimensions.")
    if not 0 < threshold <= 1 or not 0 <= min_fraction <= 1:
        raise ValueError("Threshold must be in (0, 1]; min_fraction in [0, 1].")
    mask = confidence >= threshold
    fraction = float(mask.mean())
    present = bool(mask.any() and fraction >= min_fraction)
    values = (rgb[mask].mean(axis=0, dtype=np.float64) / 255).tolist() if present else None
    rgba = np.zeros((*rgb.shape[:2], 4), dtype=np.uint8)
    rgba[mask, :3] = rgb[mask]
    rgba[mask, 3] = 255
    return rgba, {
        "present": present,
        "rgb": values,
        "coverage": fraction,
        "pixels": int(mask.sum()),
        "threshold": float(threshold),
        "color_space": "camera-encoded RGB / 255 (not linear light)",
        "selection": "one instance mask; no biometric identity",
    }


def png_bytes(pixels):
    if pixels.ndim == 3:
        order = cv2.COLOR_RGBA2BGRA if pixels.shape[2] == 4 else cv2.COLOR_RGB2BGR
        pixels = cv2.cvtColor(pixels, order)
    ok, encoded = cv2.imencode(".png", pixels, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if not ok:
        raise RuntimeError("PNG encoding failed.")
    return encoded.tobytes()


def representative_color(rgb, mask, clusters=3):
    """Largest Lab color cluster; return its mean in the original RGB space."""
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3 or mask.shape != rgb.shape[:2]:
        raise ValueError("Expected matching RGB frame and mask")
    if type(clusters) is not int or not 2 <= clusters <= 6:
        raise ValueError("Color clusters must be an integer from 2 to 6")
    pixels = rgb[mask.astype(bool)]
    if not len(pixels):
        raise ValueError("Representative color needs foreground pixels")
    lab = cv2.cvtColor(pixels.reshape(-1, 1, 3).astype(np.float32) / 255, cv2.COLOR_RGB2LAB).reshape(-1, 3)
    # ponytail: fit at most 4096 samples, then count all foreground pixels; increase only if measured necessary.
    sample = lab[np.linspace(0, len(lab)-1, min(4096,len(lab)), dtype=int)].copy()
    centers = [sample[np.argmin(np.sum((sample - sample.mean(axis=0))**2, axis=1))]]
    for _ in range(clusters - 1):
        distances = np.min(np.sum((sample[:,None,:] - np.array(centers)[None,:,:])**2, axis=2), axis=1)
        index = int(distances.argmax())
        if distances[index] < 1e-6:
            break
        centers.append(sample[index])
    labels = np.argmin(np.sum((sample[:,None,:] - np.array(centers)[None,:,:])**2, axis=2),axis=1).astype(np.int32)
    cv2.setRNGSeed(0)
    _, _, centers = cv2.kmeans(sample, len(centers), labels,
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, .1), 1, cv2.KMEANS_USE_INITIAL_LABELS)
    labels = np.argmin(np.sum((lab[:,None,:] - centers[None,:,:])**2,axis=2),axis=1)
    counts = np.bincount(labels, minlength=len(centers))
    selected = labels == int(counts.argmax())
    return {"representative_rgb":(pixels[selected].mean(axis=0,dtype=np.float64)/255).tolist(),
            "dominant_fraction":float(selected.mean())}


class PersonSegmenter:
    def __init__(self, model_path=MODEL_PATH, device="cpu", image_size=320):
        Path(os.environ["YOLO_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
        Path(os.environ["YOLO_CONFIG_DIR"], "Ultralytics").mkdir(exist_ok=True)
        Path(os.environ["MPLCONFIGDIR"]).mkdir(parents=True, exist_ok=True)
        import torch
        from ultralytics import YOLO, settings

        settings.update({"sync": False})
        if not Path(model_path).is_file():
            raise FileNotFoundError("Model is missing. Run: .venv/bin/python prepare.py")
        torch.set_num_threads(2)
        self.model = YOLO(str(model_path), task="segment")
        self.device, self.image_size = device, image_size

    def people(self, rgb, confidence=0.45):
        result = self.model.track(
            cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), classes=[0], conf=confidence,
            imgsz=self.image_size, device=self.device, retina_masks=True,
            max_det=12, verbose=False, save=False, persist=True, tracker="bytetrack.yaml",
        )[0]
        if result.masks is None:
            return []
        masks = result.masks.data.cpu().numpy()
        boxes = result.boxes.xyxy.cpu().numpy()
        scores = result.boxes.conf.cpu().numpy()
        ids = result.boxes.id.cpu().numpy() if result.boxes.id is not None else [None] * len(boxes)
        people = []
        # Slots are left-to-right; tracker IDs are temporary associations, not identity.
        for index in np.argsort(boxes[:, 0]):
            mask = masks[index]
            if mask.shape != rgb.shape[:2]:
                raise RuntimeError("YOLO mask is not aligned to its source frame.")
            people.append({"mask": mask, "box": boxes[index].tolist(), "score": float(scores[index]),
                           "track_id": int(ids[index]) if ids[index] is not None else None})
        return people

    def close(self):
        del self.model
