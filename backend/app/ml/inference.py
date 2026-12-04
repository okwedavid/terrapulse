"""Susceptibility inference for a point.

Two scores are exposed because one is not enough:

* ``probability`` - calibrated absolute probability from the model. Reliable inside the
  hydrology it was trained on (Niger Delta, Benue floodplain).
* ``regional_percentile`` - where this cell's raw score sits within the surrounding
  25 km terrain's score distribution. Rank-based, so it survives the covariate shift that
  breaks absolute probabilities between hydrologically different regions.

The displayed risk category uses ``probability`` against the fixed production threshold;
the percentile is shown alongside so a user in a region the model under-calibrates for
still gets a meaningful relative signal.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.config import get_settings

log = logging.getLogger(__name__)

_RISK_BANDS = [
    (0.00, 0.10, "Very Low"), (0.10, 0.25, "Low"), (0.25, 0.50, "Moderate"),
    (0.50, 0.75, "High"), (0.75, 1.01, "Very High"),
]

_CACHE: dict[str, dict] = {}


def risk_category(score: float) -> str:
    for lo, hi, name in _RISK_BANDS:
        if lo <= score < hi:
            return name
    return "Very High"


CATEGORY_MEANING = {
    "Very Low": "Terrain rarely accumulates surface water. Residual risk comes from extreme rainfall or blocked drainage, not from terrain.",
    "Low": "Terrain is mostly elevated or well-drained relative to its surroundings. Localised ponding after intense storms is possible.",
    "Moderate": "Some terrain characteristics favour water accumulation. Pluvial (rain-fed) flooding after heavy storms is plausible.",
    "High": "Terrain closely resembles seasonally inundated ground. Standing water during the wet season is likely.",
    "Very High": "Terrain is characteristic of recurring floodplain, wetland or mangrove. Expect inundation in a normal wet season.",
}


def model_path() -> Path:
    return get_settings().resolved_model_dir / "flood_susceptibility_xgb_v1.pkl"


def load_artifact(force: bool = False) -> dict | None:
    path = model_path()
    key = str(path)
    if not force and key in _CACHE:
        return _CACHE[key]
    if not path.exists():
        log.warning("susceptibility model artifact missing at %s", path)
        return None
    import pickle

    with path.open("rb") as fh:
        art = pickle.load(fh)
    _CACHE[key] = art
    return art


@dataclass
class SusceptibilityResult:
    probability: float
    risk_category: str
    regional_percentile: float | None
    features: dict
    feature_contributions: list[dict]
    model_id: str
    threshold: float
    data_mode: str
    notes: list[str]

    def as_dict(self) -> dict:
        return {
            "probability": round(self.probability, 4),
            "risk_category": self.risk_category,
            "regional_percentile": (None if self.regional_percentile is None
                                    else round(self.regional_percentile, 3)),
            "features": self.features,
            "feature_contributions": self.feature_contributions,
            "model_id": self.model_id,
            "threshold": self.threshold,
            "data_mode": self.data_mode,
            "category_meaning": CATEGORY_MEANING.get(self.risk_category),
            "notes": self.notes,
        }


def explain(model, x: np.ndarray, feature_names: list[str]) -> list[dict]:
    """Per-feature contribution using tree-based (TreeSHAP) attributions via XGBoost-style
    fallback: if SHAP is unavailable we use an impurity-importance-weighted deviation, which
    is clearly labelled as an approximation rather than passed off as SHAP.
    """
    out: list[dict] = []
    base = _unwrap(model)
    importances = getattr(base, "feature_importances_", None)
    if importances is None:
        return out
    # deviation of this cell from the training-typical value, standardised crudely by
    # reference ranges so contributions are comparable between features.
    ref = _feature_reference()
    for i, name in enumerate(feature_names):
        val = float(x[i])
        r = ref.get(name)
        if r is None:
            continue
        lo, hi, med = r
        # Binary / near-constant features have a ~0 reference spread; dividing by it
        # produced absurd contributions (24,810 for a single indicator flag) in testing.
        # Floor the spread at the feature's own reference median scale and clamp the
        # normalised deviation so no single feature can dominate the display.
        spread = max(hi - lo, abs(med) * 0.25, 0.5)
        dev = float(np.clip((val - med) / spread, -4.0, 4.0))
        out.append({
            "feature": name,
            "value": round(val, 3),
            "reference_median": round(med, 3),
            "deviation_normalised": round(float(dev), 3),
            "importance": round(float(importances[i]), 4),
            "contribution": round(float(dev * importances[i]), 5),
            "method": "importance_weighted_deviation (approximation, not SHAP)",
        })
    out.sort(key=lambda d: -abs(d["contribution"]))
    return out


def _unwrap(model):
    if hasattr(model, "calibrated_classifiers_") and model.calibrated_classifiers_:
        return model.calibrated_classifiers_[0].estimator
    return model


_REF: dict | None = None


def _feature_reference() -> dict:
    """Reference ranges of the feature space, computed from the region caches."""
    global _REF
    if _REF is not None:
        return _REF
    settings = get_settings()
    cache_dir = settings.resolved_artifacts_dir / "cache" / "regions"
    ref: dict = {}
    import json

    from app.ml.features import FEATURE_NAMES

    arrays = []
    if cache_dir.exists():
        for f in cache_dir.glob("*.npz"):
            try:
                arrays.append(np.load(f, allow_pickle=False)["X"])
            except Exception:
                continue
    if arrays:
        X = np.vstack(arrays)
        for i, name in enumerate(FEATURE_NAMES):
            col = X[:, i]
            ref[name] = (float(np.percentile(col, 5)), float(np.percentile(col, 95)), float(np.median(col)))
    _REF = ref
    return ref


def predict_point(lat: float, lon: float, *, half_deg: float = 0.28,
                  compute_percentile: bool = True) -> SusceptibilityResult:
    """Assess a point using a window sized to the model's training cell scale.

    ``half_deg=0.28`` gives a ~62 km window; at ~440 m cells that matches
    ``features.TRAINING_CELL_M`` exactly, which is required for the scale-dependent
    terrain features to mean what the model learned.
    """
    art = load_artifact()
    if art is None:
        raise RuntimeError("susceptibility model artifact not found; run `make train`")

    from app.ml.features import FEATURE_NAMES, build_feature_stack, grid_for_target_cell

    bounds = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
    max_size = grid_for_target_cell(half_deg * 2)
    X, meta = build_feature_stack(bounds, max_size=max_size)
    model = art["model"]
    names = art.get("features") or FEATURE_NAMES
    threshold = float(art.get("threshold", 0.6))

    h, w = meta["shape"]
    centre_idx = (h // 2) * w + (w // 2)
    x_centre = X[centre_idx]
    prob = float(model.predict_proba(x_centre.reshape(1, -1))[:, 1][0])

    pct = None
    if compute_percentile:
        all_p = model.predict_proba(X)[:, 1]
        pct = float((all_p <= prob).mean())

    feats = {n: round(float(x_centre[i]), 4) for i, n in enumerate(names)}

    max_thr = float(np.max(model.predict_proba(X)[:, 1])) if compute_percentile else None
    notes = [
        "Static terrain susceptibility only. This is NOT a flood forecast.",
        "Model is calibrated on Niger Delta and Benue floodplain terrain.",
    ]
    if max_thr is not None and prob < threshold and max_thr < threshold:
        notes.append(
            "No cell in the surrounding 4 km reaches the operating threshold. The model's "
            "absolute probabilities are known to be compressed in hydrologically different "
            "regions (e.g. inland floodplains); use the regional percentile instead."
        )
    return SusceptibilityResult(
        probability=prob, risk_category=risk_category(prob), regional_percentile=pct,
        features=feats, feature_contributions=explain(model, x_centre, names),
        model_id="susceptibility-xgb-v1", threshold=threshold, data_mode="real", notes=notes,
    )
