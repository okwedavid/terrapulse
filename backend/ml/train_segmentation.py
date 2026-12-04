#!/usr/bin/env python3
"""Train and evaluate the Sentinel-1 water segmentation U-Net.

    python -m ml.train_segmentation --epochs 12
    python -m ml.train_segmentation --report-only

Protocol: three spatially disjoint AOIs in the Niger Delta. Two are used for training,
the third is held out entirely and never seen during training or model selection. The
threshold baseline is scored on exactly the same held-out patches.

Labels are the calibrated backscatter threshold, so these metrics compare a network
against that threshold - they are NOT accuracy against a human flood survey.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.ml.flood_seg import (  # noqa: E402
    build_patches, search_rtc, to_arrays,
)
from app.ml.sar import CALIBRATED_WATER_DB  # noqa: E402
from app.ml.unet import TORCH_AVAILABLE, UNet, DiceBCELoss, binary_metrics  # noqa: E402

# Spatially disjoint AOIs. deltas are ~0.8 deg wide; these do not overlap.
# AOIs were chosen only after verifying full Sentinel-1 RTC footprint coverage for each
# (an earlier holdout fell outside every scene footprint and yielded zero patches).
AOIS = {
    "train_a": (6.60, 4.50, 7.20, 5.00),   # eastern delta interior
    "train_b": (5.40, 5.20, 6.00, 5.70),   # western delta around Warri
    # The original holdout (6.75,4.40,7.05,4.70) OVERLAPPED train_a. A unit test caught
    # this and invalidated that evaluation; the holdout now sits directly north of train_a
    # and is verified disjoint and fully covered by 7 scenes.
    "holdout": (6.60, 5.00, 7.20, 5.50),   # eastern delta, north of train_a - disjoint
}


def _overlap(a: tuple, b: tuple) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def assert_disjoint() -> None:
    """Fail fast if the spatial holdout ever overlaps a training AOI."""
    for train in ("train_a", "train_b"):
        if _overlap(AOIS[train], AOIS["holdout"]):
            raise RuntimeError(
                f"spatial holdout {AOIS['holdout']} overlaps {train} {AOIS[train]}; "
                "the held-out evaluation would be invalid")
WINDOW = ("2024-09-01", "2024-10-31")


def gather(aoi_name: str, per_side: int) -> list:
    aoi = AOIS[aoi_name]
    feats = search_rtc(aoi, *WINDOW, limit=3)
    if not feats:
        raise RuntimeError(f"no Sentinel-1 RTC scene covers {aoi_name} {aoi}")
    patches = build_patches(feats[0], aoi, per_side=per_side)
    if not patches:
        raise RuntimeError(f"no usable patches for {aoi_name}")
    return patches


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--per-side", type=int, default=4, help="patches per AOI edge")
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parents[2] / "artifacts"
    report_path = root / "reports" / "segmentation_eval.json"
    if args.report_only:
        if not report_path.exists():
            print(f"no report at {report_path}; train first", file=sys.stderr)
            return 1
        print(report_path.read_text())
        return 0

    if not TORCH_AVAILABLE:
        print("torch is not installed; install with `pip install -e .[ml]`", file=sys.stderr)
        return 2

    import torch

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    torch.set_num_threads(args.threads)

    assert_disjoint()
    t0 = time.time()
    print("acquiring Sentinel-1 RTC patches (labels = calibrated -7.5 dB threshold):")
    data = {}
    for name in AOIS:
        t = time.time()
        ps = gather(name, args.per_side)
        arr = to_arrays(ps)
        data[name] = arr
        print(f"  {name:<9} patches={len(ps):>3} water={arr['y'].mean()*100:5.2f}%  ({time.time()-t:.0f}s)")

    Xtr = np.concatenate([data["train_a"]["X"], data["train_b"]["X"]])
    Ytr = np.concatenate([data["train_a"]["y"], data["train_b"]["y"]])
    Vtr = np.concatenate([data["train_a"]["valid"], data["train_b"]["valid"]])
    Xho, Yho, Vho = data["holdout"]["X"], data["holdout"]["y"], data["holdout"]["valid"]
    print(f"\ntrain patches={len(Xtr)}  holdout patches={len(Xho)}  (disjoint AOIs)")

    device = torch.device("cpu")
    model = UNet(in_ch=2, out_ch=1, base=16, depth=3).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    lossf = DiceBCELoss(bce_weight=0.5)

    Xt = torch.from_numpy(Xtr)
    Yt = torch.from_numpy(Ytr)
    Vt = torch.from_numpy(Vtr)
    n = len(Xt)
    history = []
    for ep in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(n)
        tot = 0.0
        for i in range(0, n, args.batch):
            idx = perm[i:i + args.batch]
            opt.zero_grad()
            out = model(Xt[idx])
            loss = lossf(out, Yt[idx], Vt[idx])
            loss.backward()
            opt.step()
            tot += float(loss) * len(idx)
        sched.step()
        model.eval()
        with torch.no_grad():
            ph = torch.sigmoid(model(torch.from_numpy(Xho)))
            pred = (ph.numpy()[:, 0] > 0.5).astype("uint8")
        m = binary_metrics(pred, Yho[:, 0], Vho[:, 0])
        history.append({"epoch": ep, "train_loss": round(tot / n, 5),
                        "holdout_iou": m["iou"], "holdout_dice": m["dice"], "holdout_f1": m["f1"]})
        print(f"  epoch {ep:>2}/{args.epochs}  loss={tot/n:.4f}  holdout IoU={m['iou']:.4f} "
              f"Dice={m['dice']:.4f} F1={m['f1']:.4f} P={m['precision']:.3f} R={m['recall']:.3f}")

    # --- final held-out evaluation, plus the threshold baseline on identical patches ---
    model.eval()
    t0_inf = time.perf_counter()
    with torch.no_grad():
        prob = torch.sigmoid(model(torch.from_numpy(Xho))).numpy()[:, 0]
    inference_ms = (time.perf_counter() - t0_inf) * 1000
    pred_ml = (prob > 0.5).astype("uint8")
    ml_metrics = binary_metrics(pred_ml, Yho[:, 0], Vho[:, 0])

    # baseline: the raw threshold, evaluated on the same pixels
    mu, sd = float(data["holdout"]["mean"][0]), float(data["holdout"]["mean"][1])
    vv_db = Xho[:, 0] * sd + mu
    base_pred = (vv_db < CALIBRATED_WATER_DB).astype("uint8")
    base_metrics = binary_metrics(base_pred, Yho[:, 0], Vho[:, 0])

    # textbook-threshold baseline, to show what the uncalibrated convention would give
    tb_pred = (vv_db < -17.0).astype("uint8")
    textbook_metrics = binary_metrics(tb_pred, Yho[:, 0], Vho[:, 0])

    per_patch = 128 * 128
    report = {
        "task": "sentinel1_water_segmentation",
        "label_definition": f"VV backscatter < {CALIBRATED_WATER_DB} dB (calibrated threshold)",
        "important_caveat": (
            "Labels are a physical threshold on the same radar data the model consumes, not a "
            "human flood survey. Metrics measure agreement with that threshold, and are not a "
            "flood-detection accuracy claim."
        ),
        "protocol": {
            "train_aois": {"train_a": AOIS["train_a"], "train_b": AOIS["train_b"]},
            "holdout_aoi": AOIS["holdout"],
            "spatially_disjoint": True,
            "acquisition_window": WINDOW,
            "epochs": args.epochs, "lr": args.lr, "batch": args.batch, "seed": args.seed,
        },
        "dataset": {
            "train_patches": int(len(Xtr)), "holdout_patches": int(len(Xho)),
            "patch_px": 128, "train_pixels": int(len(Xtr) * per_patch),
            "holdout_pixels": int(len(Xho) * per_patch),
            "train_water_fraction": round(float(Ytr.mean()), 5),
            "holdout_water_fraction": round(float(Yho.mean()), 5),
        },
        "model": {
            "architecture": "U-Net (2 in-ch, base 16, depth 3)",
            "params": int(sum(p.numel() for p in model.parameters())),
            "loss": "Dice + BCE (0.5/0.5), valid-pixel masked",
            "optimiser": "AdamW lr=%.1e wd=1e-4, cosine schedule" % args.lr,
        },
        "held_out_results": {
            "unet": ml_metrics,
            "threshold_baseline_calibrated": base_metrics,
            "threshold_baseline_textbook_-17dB": textbook_metrics,
        },
        "inference_latency_ms_per_patch": round(inference_ms / max(1, len(Xho)), 2),
        "training_history": history,
        "elapsed_s": round(time.time() - t0, 1),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2))

    # save weights + sidecar
    wpath = root / "models" / "flood_segmentation_unet_v1.pt"
    wpath.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "state_dict": model.state_dict(),
        "arch": {"in_ch": 2, "out_ch": 1, "base": 16, "depth": 3},
        "normalisation": {"mean_db": float(data["holdout"]["mean"][0]),
                          "sd_db": float(data["holdout"]["mean"][1])},
        "threshold": 0.5,
        "label_threshold_db": CALIBRATED_WATER_DB,
        "metrics": ml_metrics,
    }, wpath)

    print("\n=== HELD-OUT RESULTS (disjoint AOI) ===")
    hdr = f"{'method':<32}{'IoU':>8}{'Dice':>8}{'F1':>8}{'Prec':>8}{'Recall':>8}"
    print(hdr); print("-" * len(hdr))
    for label, m in (("U-Net v1", ml_metrics),
                     ("threshold -7.5 dB (calibrated)", base_metrics),
                     ("threshold -17 dB (textbook)", textbook_metrics)):
        print(f"{label:<32}{m['iou']:>8.4f}{m['dice']:>8.4f}{m['f1']:>8.4f}{m['precision']:>8.4f}{m['recall']:>8.4f}")
    print(f"\ninference: {report['inference_latency_ms_per_patch']} ms/patch (CPU, 128x128)")
    print(f"saved weights -> {wpath} ({wpath.stat().st_size/1e6:.2f} MB)")
    print(f"saved report  -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
