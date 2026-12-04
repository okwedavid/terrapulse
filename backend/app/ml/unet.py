"""U-Net for Sentinel-1 water segmentation (PyTorch, CPU-friendly).

Deliberately small: 2 input channels, base width 16, three downsampling stages. It must
train on a laptop CPU in minutes, and the task (binary water/land from 2-band radar) does
not justify a large backbone. No pretrained encoder is used: ImageNet weights are trained on
RGB natural images and transfer poorly to single/dual-polarisation radar backscatter, and
we have no pretrained SAR encoder that is licence-compatible here. That is a recorded
decision, not an oversight.
"""
from __future__ import annotations

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    TORCH_AVAILABLE = True
except ImportError:  # pragma: no cover
    TORCH_AVAILABLE = False


if TORCH_AVAILABLE:

    class DoubleConv(nn.Module):
        def __init__(self, cin: int, cout: int):
            super().__init__()
            self.net = nn.Sequential(
                nn.Conv2d(cin, cout, 3, padding=1, bias=False),
                nn.BatchNorm2d(cout),
                nn.ReLU(inplace=True),
                nn.Conv2d(cout, cout, 3, padding=1, bias=False),
                nn.BatchNorm2d(cout),
                nn.ReLU(inplace=True),
            )

        def forward(self, x):
            return self.net(x)

    class UNet(nn.Module):
        def __init__(self, in_ch: int = 2, out_ch: int = 1, base: int = 16, depth: int = 3):
            super().__init__()
            self.downs = nn.ModuleList()
            chs = [base * (2 ** i) for i in range(depth + 1)]
            self.inc = DoubleConv(in_ch, chs[0])
            for i in range(depth):
                self.downs.append(nn.Sequential(nn.MaxPool2d(2), DoubleConv(chs[i], chs[i + 1])))
            self.ups = nn.ModuleList()
            for i in range(depth, 0, -1):
                self.ups.append(nn.ConvTranspose2d(chs[i], chs[i - 1], 2, stride=2))
            self.up_convs = nn.ModuleList([DoubleConv(chs[i - 1] * 2, chs[i - 1]) for i in range(depth, 0, -1)])
            self.out = nn.Conv2d(chs[0], out_ch, 1)

        def forward(self, x):
            feats = [self.inc(x)]
            for down in self.downs:
                feats.append(down(feats[-1]))
            x = feats[-1]
            for up, conv, skip in zip(self.ups, self.up_convs, reversed(feats[:-1]), strict=True):
                x = up(x)
                if x.shape[-2:] != skip.shape[-2:]:
                    x = F.interpolate(x, size=skip.shape[-2:], mode="nearest")
                x = conv(torch.cat([x, skip], dim=1))
            return self.out(x)


    class DiceBCELoss(nn.Module):
        """Dice + BCE. Dice handles the heavy water/land class imbalance; BCE stabilises
        early training. Computed on valid pixels only."""

        def __init__(self, bce_weight: float = 0.5, smooth: float = 1.0):
            super().__init__()
            self.bce_weight = bce_weight
            self.smooth = smooth

        def forward(self, logits, target, valid=None):
            prob = torch.sigmoid(logits)
            bce = F.binary_cross_entropy_with_logits(logits, target, reduction="none")
            if valid is not None:
                v = valid.float()
                bce = (bce * v).sum() / v.sum().clamp_min(1.0)
                p, t = prob * v, target * v
            else:
                bce = bce.mean()
                p, t = prob, target
            inter = (p * t).sum()
            dice = 1 - (2 * inter + self.smooth) / (p.sum() + t.sum() + self.smooth)
            return self.bce_weight * bce + (1 - self.bce_weight) * dice


def binary_metrics(pred: np.ndarray, true: np.ndarray, valid: np.ndarray | None = None) -> dict:
    """IoU, Dice, precision, recall, F1 - computed on valid pixels only."""
    p = pred.astype(bool).ravel()
    t = true.astype(bool).ravel()
    if valid is not None:
        v = valid.astype(bool).ravel()
        p, t = p[v], t[v]
    tp = int((p & t).sum())
    fp = int((p & ~t).sum())
    fn = int((~p & t).sum())
    tn = int((~p & ~t).sum())
    eps = 1e-9
    iou = tp / (tp + fp + fn + eps)
    dice = 2 * tp / (2 * tp + fp + fn + eps)
    prec = tp / (tp + fp + eps)
    rec = tp / (tp + fn + eps)
    f1 = 2 * prec * rec / (prec + rec + eps)
    return {
        "iou": round(float(iou), 4), "dice": round(float(dice), 4),
        "precision": round(float(prec), 4), "recall": round(float(rec), 4),
        "f1": round(float(f1), 4),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "n_pixels": int(tp + fp + fn + tn),
        "positive_rate": round(float(t.sum() / max(1, t.size)), 5),
    }
