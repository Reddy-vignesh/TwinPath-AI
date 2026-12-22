"""Compare historical wage benchmarks by occupation using four held-out quarters."""

import csv
import json
import runpy
import sys
from collections import defaultdict
from pathlib import Path

from plfs_2023_24 import load_groups, quantiles

HERE = Path(__file__).resolve().parent
QUARTERS = {"Q1", "Q2", "Q3", "Q4"}


def quartiles(rows):
    return quantiles([(pay, weight) for pay, weight, _ in rows])


def compare(rows, pooled):
    errors = defaultdict(float)
    mass = covered = 0.0
    folds = {}
    for q in sorted(QUARTERS):
        train = [r for r in rows if r[2] != q]
        test = [r for r in rows if r[2] == q]
        lo, mid, hi = quartiles(train)
        estimates = {
            "pooled": pooled[q],
            "occupation": mid,
            "blend": 0.75 * mid + 0.25 * pooled[q],
        }
        fold = {}
        for name, estimate in estimates.items():
            loss = sum(w * abs(pay - estimate) for pay, w, _ in test)
            errors[name] += loss
            fold[name] = round(loss / sum(w for _, w, _ in test))
        folds[q] = fold
        mass += sum(w for _, w, _ in test)
        covered += sum(w for pay, w, _ in test if lo <= pay <= hi)
    return {
        "mae_inr": {k: round(v / mass) for k, v in errors.items()},
        "quarter_mae_inr": folds,
        "iqr_coverage": round(covered / mass, 3),
    }


def main(path):
    with (HERE / "careers.csv").open(encoding="utf-8") as f:
        mapping = list(csv.DictReader(f))
    catalog = runpy.run_path(str(HERE.parents[1] / "backend/app/ml/seed_data.py"))[
        "CAREER_SEED_DATA"
    ]
    if sorted(r["career"] for r in mapping) != sorted(c["title"] for c in catalog):
        raise ValueError("Mapping must cover every catalog title exactly once")
    groups = load_groups(path)
    all_rows = [row for group in groups.values() for row in group]
    if {r[2] for r in all_rows} != QUARTERS:
        raise ValueError("Unexpected survey quarters")
    pooled = {q: quartiles([r for r in all_rows if r[2] != q])[1] for q in QUARTERS}
    results = {}
    for code in sorted({r["primary"] for r in mapping if r["primary"]}):
        rows = groups[code]
        if len(rows) < 100 or min(sum(r[2] == q for r in rows) for q in QUARTERS) < 20:
            results[code] = {"status": "insufficient sample"}
            continue
        results[code] = {
            "n": len(rows),
            "monthly_inr": quartiles(rows),
            **compare(rows, pooled),
        }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
