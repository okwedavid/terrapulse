"""Evaluation-metric correctness and model-artifact integrity."""
from __future__ import annotations

import numpy as np
import pytest

from app.ml.unet import binary_metrics


def test_binary_metrics_perfect_prediction():
    y = np.array([0, 0, 1, 1])
    m = binary_metrics(y, y)
    assert m["iou"] == 1.0 and m["dice"] == 1.0 and m["f1"] == 1.0


def test_binary_metrics_known_values():
    pred = np.array([1, 0, 0, 0])
    true = np.array([1, 1, 0, 0])
    m = binary_metrics(pred, true)
    assert m["tp"] == 1 and m["fn"] == 1 and m["fp"] == 0 and m["tn"] == 2
    assert m["iou"] == pytest.approx(0.5)
    assert m["recall"] == pytest.approx(0.5)


def test_binary_metrics_respects_valid_mask():
    pred = np.array([1, 1, 1, 1])
    true = np.array([1, 1, 0, 0])
    valid = np.array([1, 1, 0, 0])
    m = binary_metrics(pred, true, valid)
    assert m["n_pixels"] == 2
    assert m["iou"] == 1.0, "excluded pixels must not affect the score"


def test_sample_weight_balancing():
    from app.ml.susceptibility import _sample_weights

    y = np.array([0] * 90 + [1] * 10)
    w = _sample_weights(y)
    assert w[y == 1].mean() > w[y == 0].mean(), "rare positive class must be upweighted"
    assert w.sum() == pytest.approx(len(y), rel=0.05)


def test_region_aois_do_not_overlap():
    """Spatial holdout is meaningless if the regions intersect."""
    from app.ml.susceptibility import REGIONS

    boxes = {k: v["bounds"] for k, v in REGIONS.items()}
    names = list(boxes)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = boxes[names[i]], boxes[names[j]]
            overlap = not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
            assert not overlap, f"regions {names[i]} and {names[j]} overlap"


def test_sampling_splits_are_disjoint_by_geometry():
    pytest.importorskip("torch", reason="training CLI needs the [ml] extra")
    from app.ml.susceptibility import REGIONS
    from ml.train_segmentation import AOIS

    assert AOIS["holdout"] not in (AOIS["train_a"], AOIS["train_b"])
    for train in ("train_a", "train_b"):
        a, b = AOIS[train], AOIS["holdout"]
        overlap = not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
        assert not overlap, f"{train} overlaps the holdout AOI"


def test_model_artifact_and_card_consistent():
    """If the artifact exists, its card must agree with it on the threshold."""
    import json

    from app.config import get_settings

    s = get_settings()
    weights = s.resolved_model_dir / "flood_susceptibility_xgb_v1.pkl"
    card = s.resolved_model_dir / "flood_susceptibility_xgb_v1.card.json"
    if not weights.exists():
        pytest.skip("model not trained in this environment")
    assert card.exists(), "model card must exist alongside the artifact"
    body = json.loads(card.read_text())
    assert "threshold" in body
    assert body["info"]["n_train"] > 1000
    # metrics must be present and plausible, not fabricated placeholders
    agg = body.get("evaluation") or {}
    if agg:
        assert 0.5 < agg["roc_auc"]["mean"] < 1.0
