"""Offline evaluation of xgb-0001 on the held-out PaySim replay pool (Flow A, card S1-24).

DEFINITIONS, FIXED BEFORE THE REPLAY LABELS ARE READ (commit this file first, then run it; the output
records the git commit and whether this file was modified, so the order can be shown in the report).

  1. Rows. The replay pool is the rows from `splits.replay.row_start` in docs/split_boundaries.json to
     the end. The denominator is the scored rows (TRANSFER + CASH_OUT), as in S1-11 (gate G6). The
     all-rows fraud rate is reported alongside.
  2. Model and thresholds. models/xgb-0001.joblib, with the two thresholds stored in the artifact
     (chosen on validation, frozen in S1-11). NOTHING is re-tuned here.
  3. Scores. Features come from ONE chronological pass of the shared feature function over all rows
     (state carries across the boundary). The live stream computes the same features: priming parity
     was shown exactly (S1-09, and `prime_replay_state.py --verify`). Scores are computed and kept
     BEFORE the label columns are loaded. The label columns are then read from the PaySim data and
     written to a separate file outside data/replay/ (D-21: the producer container never sees them).
  4. Reported.
       - base rate (scored rows and all rows), PR-AUC (sklearn average_precision_score);
       - at REVIEW (flag when p >= review) and at HIGH_RISK (flag when p >= high_risk): tp, fp, fn, tn,
         precision, recall, F1, flagged per 1000 scored rows;
       - the tier table: APPROVE / REVIEW / HIGH_RISK rows, frauds, share of all frauds, fraud rate;
       - recall at REVIEW by type (TRANSFER, CASH_OUT);
       - rule baselines R1, R2, R3 on the same rows (FEATURE_SPEC section 6.1, definitions unchanged);
       - approximate bootstrap intervals (200 resamples of the rows, seed 42, percentiles 2.5 and 97.5)
         for PR-AUC and for precision and recall at both thresholds. The bootstrap resamples rows and
         ignores that rows of one account or step are related, so the intervals are probably too narrow.
  5. Comparison. Validation and test numbers at the SAME thresholds are copied from
     docs/results/baseline_metrics.json. Only recall is comparable across splits. Precision, flagged
     per 1000 and PR-AUC depend on the base rate of the split (test 0.00454, replay about 0.0207).
  6. No decision follows from this run. No threshold, model, feature or schema change is made on the
     basis of these numbers; a change would be a new model version evaluated on data not used here.
  7. `--check-db` (optional) compares the offline score of every `paysim:<row>` prediction stored in
     Postgres with the stored fraud_probability: a train/serve consistency check of the live pipeline.

What this does not show: performance on Nepali traffic (PaySim is synthetic), a guarantee of any
latency or throughput, or generalisation beyond one chronological split and one seed. Whether the
replay labels were read by anyone else (for example an earlier Random Forest script) is unconfirmed;
xgb-0001 was selected on validation only (D-15), so such a reading cannot have influenced it.

Run from the repository root, .venv active:
    $env:PYTHONPATH = ".;core-api"
    python scripts\\evaluate_replay_pool.py            # add --check-db after a Flow A run
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402

from shared.features.batch import build_feature_table  # noqa: E402
from shared.features.core import (  # noqa: E402
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    PAYSIM_COLUMN_MAP,
    SCORED_TYPES,
)

SELF = Path(__file__).resolve()
PAYSIM_PARQUET = ROOT / "data" / "cache" / "paysim.parquet"
PAYSIM_CSV = ROOT / "data" / "raw" / "paysim.csv"
SPLITS_JSON = ROOT / "docs" / "split_boundaries.json"
BASELINE_JSON = ROOT / "docs" / "results" / "baseline_metrics.json"
DEFAULT_MODEL = ROOT / "models" / "xgb-0001.joblib"
DEFAULT_LABELS_OUT = ROOT / "data" / "replay_labels" / "replay_pool_labels.parquet"
DEFAULT_OUT = ROOT / "docs" / "results" / "replay_evaluation_xgb-0001"

BULK_AMOUNT = 200_000  # R3, from PaySim's documentation; not tuned (FEATURE_SPEC 6.1)
BOOTSTRAP_B = 200
SEED = 42
SRC_COLUMNS = list(PAYSIM_COLUMN_MAP)


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


# ------------------------------------------------------------------ data
def load_frame() -> pd.DataFrame:
    """Feature columns only; the label columns are not read here."""
    if PAYSIM_PARQUET.is_file():
        df = pd.read_parquet(PAYSIM_PARQUET, columns=SRC_COLUMNS)
    else:
        df = pd.read_csv(PAYSIM_CSV, usecols=SRC_COLUMNS)
    return df[SRC_COLUMNS].reset_index(drop=True)


def load_labels() -> pd.DataFrame:
    cols = ["isFraud", "isFlaggedFraud"]
    if PAYSIM_PARQUET.is_file():
        lab = pd.read_parquet(PAYSIM_PARQUET, columns=cols)
    else:
        lab = pd.read_csv(PAYSIM_CSV, usecols=cols)
    return lab[cols].reset_index(drop=True)


def load_artifact(path: Path) -> dict:
    return joblib.load(path)


def replay_boundary() -> tuple[int, dict]:
    splits = json.loads(SPLITS_JSON.read_text(encoding="utf-8"))["splits"]
    return int(splits["replay"]["row_start"]), splits["replay"]


# ------------------------------------------------------------------ metrics
def confusion(flag: np.ndarray, y: np.ndarray) -> dict:
    tp = int(np.sum(flag & (y == 1)))
    fp = int(np.sum(flag & (y == 0)))
    fn = int(np.sum(~flag & (y == 1)))
    tn = int(np.sum(~flag & (y == 0)))
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else (0.0 if tp + fp and tp + fn else None)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": precision, "recall": recall, "f1": f1,
        "flagged": tp + fp, "flagged_per_1000": 1000 * (tp + fp) / len(y),
    }


def tier_of(p: np.ndarray, review: float, high_risk: float) -> np.ndarray:
    """API_CONTRACT section 5: p < review APPROVE; review <= p < high_risk REVIEW; p >= high_risk HIGH_RISK."""
    return np.where(p >= high_risk, "HIGH_RISK", np.where(p >= review, "REVIEW", "APPROVE"))


def tier_table(tiers: np.ndarray, y: np.ndarray) -> dict:
    total_fraud = int(y.sum())
    out = {}
    for name in ("APPROVE", "REVIEW", "HIGH_RISK"):
        mask = tiers == name
        rows, fraud = int(mask.sum()), int(y[mask].sum())
        out[name] = {
            "rows": rows,
            "share_of_rows": rows / len(y),
            "fraud": fraud,
            "share_of_all_fraud": fraud / total_fraud if total_fraud else None,
            "fraud_rate_in_tier": fraud / rows if rows else None,
        }
    return out


def bootstrap(p: np.ndarray, y: np.ndarray, review: float, high_risk: float) -> dict:
    rng = np.random.default_rng(SEED)
    n = len(y)
    draws = {k: [] for k in ("pr_auc", "precision_review", "recall_review", "precision_high_risk", "recall_high_risk")}
    for _ in range(BOOTSTRAP_B):
        idx = rng.integers(0, n, n)
        yb, pb = y[idx], p[idx]
        draws["pr_auc"].append(average_precision_score(yb, pb))
        for label, thr in (("review", review), ("high_risk", high_risk)):
            c = confusion(pb >= thr, yb)
            draws[f"precision_{label}"].append(np.nan if c["precision"] is None else c["precision"])
            draws[f"recall_{label}"].append(np.nan if c["recall"] is None else c["recall"])
    return {
        k: {"low": float(np.nanpercentile(v, 2.5)), "high": float(np.nanpercentile(v, 97.5))}
        for k, v in draws.items()
    }


def evaluate(p: np.ndarray, y: np.ndarray, types: np.ndarray, drained: np.ndarray, amount: np.ndarray,
             flagged_fraud: np.ndarray, review: float, high_risk: float, with_bootstrap: bool = True) -> dict:
    tiers = tier_of(p, review, high_risk)
    result = {
        "scored_rows": int(len(y)),
        "fraud": int(y.sum()),
        "base_rate_scored": float(y.mean()),
        "pr_auc": float(average_precision_score(y, p)),
        "review": confusion(p >= review, y),
        "high_risk": confusion(p >= high_risk, y),
        "tiers": tier_table(tiers, y),
        "recall_at_review_by_type": {
            t: confusion((p >= review)[types == t], y[types == t])["recall"] for t in sorted(SCORED_TYPES)
        },
        "rules": {
            "R1 isFlaggedFraud=1": confusion(flagged_fraud == 1, y),
            "R2 drained": confusion(drained == 1, y),
            "R3 drained & amount>200,000": confusion((drained == 1) & (amount > BULK_AMOUNT), y),
        },
    }
    if with_bootstrap:
        result["bootstrap_95"] = bootstrap(p, y, review, high_risk)
    return result


# ------------------------------------------------------------------ run
def git_info() -> dict:
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        except Exception:
            return None
    return {
        "git_head": git("rev-parse", "HEAD"),
        "this_script_modified_since_commit": bool(git("status", "--porcelain", "--", str(SELF.relative_to(ROOT)))),
        "script_sha256": hashlib.sha256(SELF.read_bytes()).hexdigest(),
    }


def reference_metrics() -> dict:
    if not BASELINE_JSON.is_file():
        return {}
    model = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))["models"]["xgb__all12"]
    return {
        "validation": {"review": model["validation"]["review"], "high_risk": model["validation"]["high_risk"]},
        "test": {"review": model["final"]["review"], "high_risk": model["final"]["high_risk"],
                 "pr_auc": model["final"]["pr_auc"]},
        "base_rates": {"validation": 0.0013448217285441952, "test": 0.004542753287662743},
    }


async def stored_probabilities(dsn: str, model_version: str):
    import asyncpg

    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(
            "SELECT transaction_id, fraud_probability, risk_tier FROM fraud_predictions "
            "WHERE model_version = $1 AND transaction_id LIKE 'paysim:%'", model_version)
    finally:
        await conn.close()


def check_db(scores: pd.Series, tiers: pd.Series, model_version: str) -> dict:
    dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    rows = asyncio.run(stored_probabilities(dsn, model_version))
    diffs, tier_mismatch, missing = [], 0, 0
    for r in rows:
        idx = int(r["transaction_id"].split(":")[1])
        if idx not in scores.index:
            missing += 1
            continue
        diffs.append(abs(float(r["fraud_probability"]) - float(scores.loc[idx])))
        tier_mismatch += int(r["risk_tier"] != tiers.loc[idx])
    return {
        "stored_predictions_compared": len(diffs),
        "not_in_offline_scored_rows": missing,
        "max_abs_diff_offline_vs_stored": max(diffs) if diffs else None,
        "tier_mismatches": tier_mismatch,
    }


def run(args) -> dict:
    started = datetime.now(timezone.utc)
    row_start, replay_meta = replay_boundary()
    artifact = load_artifact(Path(args.model))
    model_version = artifact["model_version"]
    review, high_risk = float(artifact["thresholds"]["review"]), float(artifact["thresholds"]["high_risk"])
    if list(artifact["feature_names"]) != list(FEATURE_NAMES) or artifact["feature_schema_version"] != FEATURE_SCHEMA_VERSION:
        raise RuntimeError("Artifact feature names or schema version differ from shared/features")
    log(f"{model_version}: review={review}, high_risk={high_risk} (frozen, not re-tuned)")

    t = time.time()
    df = load_frame()
    if len(df) - row_start != int(replay_meta["rows"]):
        raise RuntimeError("Replay pool size in the data differs from docs/split_boundaries.json")
    feats, _ = build_feature_table(df, validate=False)  # one chronological pass, labels not loaded
    feats = feats.loc[feats.index >= row_start]
    log(f"Features for {len(feats):,} scored replay rows in {time.time() - t:.0f} s")

    p = artifact["estimator"].predict_proba(feats[list(FEATURE_NAMES)])[:, 1].astype(float)
    scores = pd.Series(p, index=feats.index)
    tiers = pd.Series(tier_of(p, review, high_risk), index=feats.index)
    log("Scores computed and fixed; loading the labels now")

    labels = load_labels().iloc[row_start:]
    out_path = Path(args.labels_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    label_frame = labels.rename_axis("source_row_index").reset_index()
    label_frame.to_csv(out_path, index=False) if out_path.suffix == ".csv" else label_frame.to_parquet(out_path, index=False)
    log(f"Replay labels written to {out_path} (outside data/replay, D-21)")

    tail = df.iloc[row_start:]
    scored_mask = tail["type"].isin(list(SCORED_TYPES)).to_numpy()
    y_all = labels["isFraud"].to_numpy()
    y = y_all[scored_mask].astype(int)
    result = evaluate(
        p=p, y=y,
        types=tail.loc[feats.index, "type"].astype(str).to_numpy(),
        drained=feats["orig_drained"].to_numpy(),
        amount=tail.loc[feats.index, "amount"].to_numpy(),
        flagged_fraud=labels["isFlaggedFraud"].to_numpy()[scored_mask],
        review=review, high_risk=high_risk,
    )
    result.update({
        "model_version": model_version,
        "thresholds": {"review": review, "high_risk": high_risk},
        "replay_rows_all_types": int(len(tail)),
        "fraud_all_rows": int(y_all.sum()),
        "base_rate_all_rows": float(y_all.mean()),
        "reference": reference_metrics(),
        "run": {"started_utc": started.isoformat(), "finished_utc": datetime.now(timezone.utc).isoformat(),
                "seed": SEED, "bootstrap_b": BOOTSTRAP_B, **git_info()},
    })
    if args.check_db:
        result["db_consistency"] = check_db(scores, tiers, model_version)
        log(f"DB consistency: {result['db_consistency']}")
    return result


# ------------------------------------------------------------------ output
def fmt(x, nd=4):
    return "n/a" if x is None else (f"{x:,}" if isinstance(x, int) else f"{x:.{nd}f}")


def conf_row(label: str, c: dict) -> str:
    return (f"| {label} | {c['tp']:,} | {c['fp']:,} | {c['fn']:,} | {c['tn']:,} | {fmt(c['precision'])} | "
            f"{fmt(c['recall'])} | {fmt(c['f1'])} | {fmt(c['flagged_per_1000'], 2)} |")


def to_markdown(r: dict) -> str:
    ref = r.get("reference", {})
    lines = [
        f"# Replay-pool evaluation of {r['model_version']} (S1-24)", "",
        f"Run: {r['run']['finished_utc']} | git `{(r['run']['git_head'] or 'unknown')[:10]}` | script modified since commit: "
        f"{r['run']['this_script_modified_since_commit']} | seed {r['run']['seed']}", "",
        "Thresholds are the frozen artifact values; nothing was re-tuned. Denominator: scored rows (`TRANSFER` + `CASH_OUT`). "
        "Definitions: docstring of `scripts/evaluate_replay_pool.py`.", "",
        "## Observations (mechanical)", "",
        f"- Replay pool: {r['replay_rows_all_types']:,} rows, {r['scored_rows']:,} scored, {r['fraud']:,} fraud; "
        f"base rate {r['base_rate_scored']:.5f} over scored rows ({r['base_rate_all_rows']:.5f} over all rows).",
        f"- PR-AUC {r['pr_auc']:.4f} (95% interval {r['bootstrap_95']['pr_auc']['low']:.4f} to {r['bootstrap_95']['pr_auc']['high']:.4f}).",
        f"- At REVIEW: recall {fmt(r['review']['recall'])}, precision {fmt(r['review']['precision'])}, "
        f"{r['review']['fn']:,} missed frauds, {r['review']['fp']:,} false positives.",
        f"- At HIGH_RISK: recall {fmt(r['high_risk']['recall'])}, precision {fmt(r['high_risk']['precision'])}.", "",
        "## Confusion matrices", "",
        "| row | tp | fp | fn | tn | precision | recall | f1 | flagged_per_1000 |", "|---|---|---|---|---|---|---|---|---|",
        conf_row(f"{r['model_version']} flag at REVIEW (replay)", r["review"]),
        conf_row(f"{r['model_version']} flag at HIGH_RISK (replay)", r["high_risk"]),
    ]
    lines += [conf_row(name, c) for name, c in r["rules"].items()]
    lines += ["", "## Same thresholds on the earlier splits (recall is the comparable column)", "",
              "| split | base_rate | recall@review | precision@review | flagged_per_1000@review |", "|---|---|---|---|---|"]
    for split in ("validation", "test"):
        if ref.get(split):
            c = ref[split]["review"]
            lines.append(f"| {split} | {ref['base_rates'][split]:.5f} | {fmt(c['recall'])} | {fmt(c['precision'])} | {fmt(c['flagged_per_1000'], 2)} |")
    lines.append(f"| replay | {r['base_rate_scored']:.5f} | {fmt(r['review']['recall'])} | {fmt(r['review']['precision'])} | {fmt(r['review']['flagged_per_1000'], 2)} |")
    lines += ["", "## Risk tiers", "", "| tier | rows | share_of_rows | fraud | share_of_all_fraud | fraud_rate_in_tier |", "|---|---|---|---|---|---|"]
    for name, t in r["tiers"].items():
        lines.append(f"| {name} | {t['rows']:,} | {t['share_of_rows']:.4f} | {t['fraud']:,} | {fmt(t['share_of_all_fraud'])} | {fmt(t['fraud_rate_in_tier'])} |")
    lines += ["", "Recall at REVIEW by type: " + ", ".join(f"{k} {fmt(v)}" for k, v in r["recall_at_review_by_type"].items()), "",
              "## Approximate bootstrap intervals (200 resamples of rows, percentile [2.5, 97.5])", "", "| quantity | low | high |", "|---|---|---|"]
    lines += [f"| {k} | {v['low']:.4f} | {v['high']:.4f} |" for k, v in r["bootstrap_95"].items()]
    if "db_consistency" in r:
        d = r["db_consistency"]
        lines += ["", "## Live pipeline versus offline scores", "",
                  f"{d['stored_predictions_compared']} stored `paysim:<row>` predictions compared; maximum absolute difference "
                  f"{d['max_abs_diff_offline_vs_stored']}; tier mismatches {d['tier_mismatches']}."]
    lines += ["", "## Interpretation", "", "(written by hand after the numbers above were read; none yet)", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--labels-out", default=str(DEFAULT_LABELS_OUT))
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="prefix; writes <prefix>.json and <prefix>.md")
    parser.add_argument("--check-db", action="store_true", help="compare with fraud_predictions in Postgres")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)

    result = run(args)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    out.with_suffix(".md").write_text(to_markdown(result), encoding="utf-8")
    log(f"Wrote {out.with_suffix('.json')} and {out.with_suffix('.md')}")


if __name__ == "__main__":
    main()