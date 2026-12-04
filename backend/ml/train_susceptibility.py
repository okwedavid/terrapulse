#!/usr/bin/env python3
"""Reproducible training + evaluation CLI for the flood susceptibility model.

    python -m ml.train_susceptibility --grid 200
    python -m ml.train_susceptibility --compare        # RF baseline vs XGBoost
    python -m ml.train_susceptibility --report-only    # reprint stored metrics

Everything is deterministic given --seed. Region features are cached under
artifacts/cache/regions so evaluation re-runs do not re-download imagery.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# make `app` importable when run as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ml.susceptibility import (  # noqa: E402
    PRODUCTION_THRESHOLD, REGIONS, EvalReport, leave_one_region_out, load_all_regions,
    make_rf, make_xgb, save_model, train_final,
)


def _print_report(label: str, rep: EvalReport) -> None:
    print(f"\n=== {label} ===")
    print(f"protocol: {rep.config.get('protocol')}")
    hdr = f"{'held-out region':<14}{'AUC':>8}{'AvgPrec':>9}{'F1':>8}{'Prec':>8}{'Recall':>8}{'Brier':>8}"
    print(hdr)
    print("-" * len(hdr))
    for f in rep.folds:
        m = f.metrics
        def g(k):
            v = m.get(k)
            return f"{v:.4f}" if isinstance(v, (int, float)) else "  n/a"
        print(f"{f.held_out:<14}{g('roc_auc'):>8}{g('average_precision'):>9}"
              f"{g('f1'):>8}{g('precision'):>8}{g('recall'):>8}{g('brier'):>8}")
    agg = rep.aggregate()
    print("-" * len(hdr))
    for k in ("roc_auc", "average_precision", "f1", "brier"):
        if k in agg:
            print(f"  {k:<20} mean={agg[k]['mean']:.4f} std={agg[k]['std']:.4f} "
                  f"[{agg[k]['min']:.4f}, {agg[k]['max']:.4f}]")
    p = rep.pooled
    print(f"  pooled @{PRODUCTION_THRESHOLD}: AUC={p.get('roc_auc')} AP={p.get('average_precision')} "
          f"F1={p.get('f1')} Brier={p.get('brier')} n={p.get('n')}")
    print(f"  threshold used for headline metrics: {PRODUCTION_THRESHOLD} (fixed, pooled-curve optimum)")
    print("\n  top features:")
    for name, imp in list(rep.feature_importance.items())[:8]:
        print(f"    {name:<18}{imp:.4f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", type=int, default=200, help="terrain grid size per region (default 200)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--season-months", type=int, default=2, help="GSW seasonality positive threshold")
    ap.add_argument("--compare", action="store_true", help="also evaluate the RandomForest baseline")
    ap.add_argument("--report-only", action="store_true", help="print stored card metrics, no training")
    ap.add_argument("--out", default=None, help="artifact filename")
    args = ap.parse_args(argv)

    out_root = Path(__file__).resolve().parents[2] / "artifacts"
    if args.report_only:
        card = out_root / "models" / "flood_susceptibility_xgb_v1.card.json"
        if not card.exists():
            print(f"no model card at {card}; run training first", file=sys.stderr)
            return 1
        print(card.read_text())
        return 0

    t0 = time.time()
    print(f"loading {len(REGIONS)} regions at grid={args.grid} (cached):")
    regions = load_all_regions(max_size=args.grid, season_months=args.season_months)
    for name, r in regions.items():
        print(f"  {name:<12} cells={r.X.shape[0]:>7} positives={int(r.y.sum()):>5} "
              f"rate={r.meta['positive_rate']*100:.2f}%  ({REGIONS[name]['label']})")

    results: dict[str, dict] = {}

    if args.compare:
        rep_rf = leave_one_region_out(regions, model_factory=make_rf, model_name="random_forest",
                                      calibrate=False, seed=args.seed)
        _print_report("BASELINE: RandomForest (leave-one-region-out)", rep_rf)
        results["random_forest"] = {"aggregate": rep_rf.aggregate(), "pooled": rep_rf.pooled}

    rep = leave_one_region_out(regions, model_factory=make_xgb, model_name="xgboost",
                               calibrate=False, seed=args.seed)
    _print_report("PRODUCTION CANDIDATE: XGBoost (leave-one-region-out)", rep)

    model, thr, info = train_final(regions, seed=args.seed, model_factory=make_xgb, calibrate=False)
    info["production_threshold"] = PRODUCTION_THRESHOLD
    path = save_model(model, out_root / "models" / (args.out or "flood_susceptibility_xgb_v1.pkl"),
                      PRODUCTION_THRESHOLD, info, rep)
    print(f"\nsaved model  -> {path}  ({path.stat().st_size/1e6:.2f} MB)")
    print(f"saved card   -> {path.with_suffix('.card.json')}")
    print(f"trained on   -> {info['n_train']} cells, {len(regions)} regions, seed={args.seed}")
    print(f"elapsed      -> {time.time()-t0:.0f}s")

    if results:
        (out_root / "reports").mkdir(parents=True, exist_ok=True)
        (out_root / "reports" / "susceptibility_baseline_comparison.json").write_text(
            json.dumps(results, indent=2, default=str))
        print(f"baseline comparison -> {out_root / 'reports' / 'susceptibility_baseline_comparison.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
