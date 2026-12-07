"""Run the rules on the synthetic data and score detection against the answer key.

Examples (from the project root)::

    python scripts/evaluate.py                 # every format in data/synthetic
    python scripts/evaluate.py --formats dta
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from dq_dashboard.analytics import DetectionEvaluator, QualityScorer, ValidationEngine  # noqa: E402
from dq_dashboard.data import SourceFactory  # noqa: E402
from dq_dashboard.rules import RuleFactory  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "synthetic")
    parser.add_argument("--name", default="household_survey")
    parser.add_argument("--rules", type=Path, default=ROOT / "config" / "rules.yaml")
    parser.add_argument("--formats", nargs="+", default=["csv", "xlsx", "json", "dta"])
    args = parser.parse_args(argv)

    key_path = args.data_dir / "answer_key.csv"
    if not key_path.exists():
        print(f"No answer key at {key_path}. Run scripts/generate_data.py first.")
        return 1

    ruleset = RuleFactory.load(args.rules)
    engine = ValidationEngine.from_ruleset(ruleset)
    evaluator = DetectionEvaluator.from_csv(key_path)
    roster = pd.read_csv(args.data_dir / "enumerators.csv")
    planted_weak = set(roster.loc[roster["is_weak"], "enumerator_id"])
    print(f"{len(ruleset)} rules from {ruleset.source}\n")

    all_pass = True
    for fmt in args.formats:
        t0 = time.perf_counter()
        dataset = SourceFactory.load(args.data_dir / f"{args.name}.{fmt}", columns=ruleset.columns)
        load_s = time.perf_counter() - t0
        result = engine.run(dataset)
        report = evaluator.evaluate(result)
        weakest = QualityScorer().score(result).weakest_enumerators(len(planted_weak))
        total = time.perf_counter() - t0
        weak_ok = set(weakest) == planted_weak
        print(f"=== {fmt.upper()}  ({len(dataset):,} records; load {load_s:.2f}s, "
              f"total {total:.2f}s)")
        print(report.summary())
        print(f"Weakest enumerators by score: {', '.join(weakest)}  "
              f"(planted: {', '.join(sorted(planted_weak))}) -> {'MATCH' if weak_ok else 'MISMATCH'}\n")
        all_pass &= report.passes_targets() and total < 10 and weak_ok
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
