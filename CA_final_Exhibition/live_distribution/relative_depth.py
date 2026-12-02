"""Local monocular relative depth for the public capture display."""
import base64
import cv2
import numpy as np
import torch
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

from runtime_paths import runtime_dir


class RelativeDepth:
    def __init__(self, device):
        folder = runtime_dir().parent / 'models' / 'Depth-Anything-V2-Small-hf'
        self.processor = AutoImageProcessor.from_pretrained(
            str(folder), local_files_only=True, use_fast=False)
        self.model = AutoModelForDepthEstimation.from_pretrained(
            str(folder), local_files_only=True).to(device).eval()
        self.device = device

    @torch.inference_mode()
    def levels(self, rgb, mask):
        size = (320, 180)
        levels = np.zeros(size[::-1], dtype=np.uint8)
        if mask.any():
            inputs = self.processor(images=rgb, size={'height': 252, 'width': 252},
                                    return_tensors='pt').to(self.device)
            prediction = self.model(**inputs).predicted_depth[0].float().cpu().numpy()
            depth = cv2.resize(prediction, (rgb.shape[1], rgb.shape[0]))
            lo, hi = np.percentile(depth, (2, 98))
            if not np.isfinite([lo, hi]).all():
                raise ValueError('Invalid relative depth')
            coverage = cv2.resize(mask.astype(np.float32), size, interpolation=cv2.INTER_AREA)
            pooled = cv2.resize(depth * mask, size, interpolation=cv2.INTER_AREA)
            keep = coverage >= 0.5
            values = pooled[keep] / coverage[keep]
            normalized = np.clip((values - lo) / max(hi - lo, 1e-6), 0, 1)
            levels[keep] = 1 + np.rint(normalized * 31).astype(np.uint8)
        return levels

    def grid(self, rgb, mask):
        return base64.b64encode(self.levels(rgb, mask)).decode('ascii')
