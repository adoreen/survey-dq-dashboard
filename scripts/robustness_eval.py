"""Robustness evaluation beyond the main seed-42 run.

Part A re-runs detection on independently generated surveys (other seeds, a different error mix,
a larger survey) and reports a record-level confusion matrix with precision, recall and F1.

Part B starts from clean records and makes controlled changes: values just inside and just outside
the rule limits, plausible-but-wrong values, partial missingness, skip-logic breaks, near-duplicates,
borderline interview lengths and moderate versus extreme incomes. It shows both what the rules catch
and what they are not designed to catch.

    python scripts/robustness_eval.py            (from the project root; writes reports/robustness.md)
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from dq_dashboard.analytics import DetectionEvaluator, ValidationEngine  # noqa: E402
from dq_dashboard.data import SourceFactory  # noqa: E402
from dq_dashboard.rules import RuleFactory  # noqa: E402
from dq_dashboard.synthetic.generator import GeneratorConfig, SyntheticSurveyGenerator  # noqa: E402

RULESET = RuleFactory.load(ROOT / "config" / "rules.yaml")
ENGINE = ValidationEngine.from_ruleset(RULESET)
TMP = Path(tempfile.mkdtemp(prefix="dq-robust-"))


def run(frame: pd.DataFrame, name: str):
    path = TMP / f"{name}.csv"
    frame.to_csv(path, index=False)
    return ENGINE.run(SourceFactory.load(path, columns=RULESET.columns))


# ---------------------------------------------------------------------------------- Part A
def part_a() -> list[str]:
    scenarios = [
        ("Seed 42 (main evaluation)", GeneratorConfig(seed=42)),
        ("Seed 7", GeneratorConfig(seed=7)),
        ("Seed 123", GeneratorConfig(seed=123)),
        ("Seed 2026", GeneratorConfig(seed=2026)),
        ("Different error mix (seed 99)", GeneratorConfig(seed=99, category_weights={
            "range": 0.05, "consistency": 0.10, "missing": 0.35,
            "skip_logic": 0.05, "duration": 0.10, "outlier": 0.35})),
        ("Higher error rates (seed 314)", GeneratorConfig(seed=314, normal_error_rate=(0.08, 0.12),
                                                          weak_error_rate=(0.35, 0.45))),
        ("Larger survey, 20,000 records (seed 5)", GeneratorConfig(seed=5, n_records=20000)),
    ]
    out = ["| Scenario | Records | Planted (records) | TP | FP | FN | TN | Precision | Recall | F1 | Time (s) |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label, cfg in scenarios:
        survey = SyntheticSurveyGenerator(cfg).generate()
        t0 = time.perf_counter()
        result = run(survey.data, f"gen-{cfg.seed}-{cfg.n_records}")
        secs = time.perf_counter() - t0
        planted = set(survey.answer_key["record_id"])
        flagged = result.flagged_record_ids
        allr = set(survey.data["record_id"])
        tp, fp = len(flagged & planted), len(flagged - planted)
        fn, tn = len(planted - flagged), len(allr - planted - flagged)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        cat = DetectionEvaluator(survey.answer_key).evaluate(result)
        out.append(f"| {label} | {len(allr):,} | {len(planted):,} | {tp:,} | {fp} | {fn} | {tn:,} | "
                   f"{prec:.1%} | {rec:.1%} | {f1:.3f} | {secs:.2f} |")
        print(f"{label}: TP={tp} FP={fp} FN={fn} TN={tn} category recall={cat.recall:.1%}")
    return out


# ---------------------------------------------------------------------------------- Part B
def clean_base(n: int = 1000, seed: int = 11) -> pd.DataFrame:
    data = pd.read_csv(ROOT / "data" / "synthetic" / "household_survey.csv", dtype={"hh_id": str})
    key = pd.read_csv(ROOT / "data" / "synthetic" / "answer_key.csv")
    clean = data[~data["record_id"].isin(key["record_id"])]
    base = clean.sample(n=n, random_state=seed).reset_index(drop=True)
    # sanity: the untouched base must produce no flags at all
    assert not run(base, "base").flagged_record_ids, "clean base should have no flags"
    return base


def case(base: pd.DataFrame, name: str, select, change, rule_prefix: str, expect_flag: bool):
    """Apply ``change`` to the rows chosen by ``select`` and count flags from the target rule."""
    frame = base.copy()
    rows = frame.index[select(frame)][:100]
    changed = change(frame, rows)
    # a change may add records (a re-sent form); then the new copies are the records to check
    frame, ids = changed if isinstance(changed, tuple) else (changed, set(frame.loc[rows, "record_id"]))
    result = run(frame, name.replace(" ", "_")[:40])
    issues = result.issues_frame
    target = set(issues.loc[issues["rule_id"].str.startswith(rule_prefix), "record_id"]) & ids
    other = set(issues.loc[~issues["rule_id"].str.startswith(rule_prefix), "record_id"])
    untouched_flagged = result.flagged_record_ids - ids
    return name, len(ids), len(target), expect_flag, len(other & ids), len(untouched_flagged)


def part_b() -> list[str]:
    b = clean_base()
    never = b["marital_status"].eq("Never married")
    minutes = lambda f: (pd.to_datetime(f["end_time"]) - pd.to_datetime(f["start_time"]))

    def set_col(col, value):
        def change(f, rows):
            f.loc[rows, col] = value(f.loc[rows]) if callable(value) else value
            return f
        return change

    def set_length(mins):
        def change(f, rows):
            f.loc[rows, "end_time"] = (pd.to_datetime(f.loc[rows, "start_time"])
                                       + pd.Timedelta(minutes=mins)).dt.strftime("%Y-%m-%d %H:%M:%S")
            return f
        return change

    def resend_changed(new_hh: bool):
        def change(f, rows):
            copies = f.loc[rows].copy()
            copies["record_id"] = [f"COPY-{i:05d}" for i in range(len(copies))]
            copies["instance_uuid"] = [f"uuid:copy-{i}" for i in range(len(copies))]
            copies["resp_age"] = copies["resp_age"] + 1           # one answer differs
            if new_hh:
                copies["hh_id"] = [f"HH-NEW-{i:05d}" for i in range(len(copies))]
            return pd.concat([f, copies], ignore_index=True), set(copies["record_id"])
        return change

    region_median = b.groupby("region")["monthly_income_ugx"].transform("median")
    cases = [
        # --- just outside the limits: must be flagged
        case(b, "Age 14 (one below the minimum)", lambda f: never, set_col("resp_age", 14), "RNG_resp_age", True),
        case(b, "Age 100 (one above the maximum)", lambda f: f.index >= 0, set_col("resp_age", 100), "RNG_resp_age", True),
        case(b, "Household size 21 (one above the maximum)", lambda f: f.index >= 0, set_col("hh_size", 21), "RNG_hh_size", True),
        case(b, "Interview of 14 minutes", lambda f: f.index >= 0, set_length(14), "DUR_", True),
        # --- just inside the limits: must NOT be flagged
        case(b, "Age 15 (the minimum)", lambda f: never, set_col("resp_age", 15), "RNG_resp_age", False),
        case(b, "Age 99 (the maximum)", lambda f: f.index >= 0, set_col("resp_age", 99), "RNG_resp_age", False),
        case(b, "Household size 20 (the maximum)", lambda f: f.index >= 0, set_col("hh_size", 20), "RNG_hh_size", False),
        case(b, "Interview of exactly 15 minutes", lambda f: f.index >= 0, set_length(15), "DUR_", False),
        # --- partial missingness and skip logic: must be flagged
        case(b, "One core answer blank (income)", lambda f: f.index >= 0, set_col("monthly_income_ugx", np.nan), "MIS_core", True),
        case(b, "Land size given although owns_land = No", lambda f: f["owns_land"].eq("No"), set_col("land_acres", 2.5), "SKP_land", True),
        case(b, "Land size blank although owns_land = Yes", lambda f: f["owns_land"].eq("Yes"), set_col("land_acres", np.nan), "SKP_land", True),
        # --- near-duplicates
        case(b, "Re-sent with one answer changed, same household ID", lambda f: f.index >= 0, resend_changed(False), "DUP_", True),
        # --- statistical
        case(b, "Income 50 times the regional median", lambda f: f.index >= 0,
             set_col("monthly_income_ugx", lambda r: (region_median[r.index] * 50).round()), "OUT_income", True),
        case(b, "Income 3 times the regional median", lambda f: f.index >= 0,
             set_col("monthly_income_ugx", lambda r: (region_median[r.index] * 3).round()), "OUT_income", False),
        # --- plausible but wrong: not detectable by design
        case(b, "Age digits swapped, still in range (e.g. 34 to 43)",
             lambda f: (f["resp_age"] >= 18) & (f["resp_age"] < 60) & (f["resp_age"] % 10 > f["resp_age"] // 10),
             set_col("resp_age", lambda r: (r["resp_age"] % 10) * 10 + r["resp_age"] // 10), "RNG_resp_age", True),
        case(b, "Household size off by one", lambda f: f["hh_size"] < 19, set_col("hh_size", lambda r: r["hh_size"] + 1), "RNG_hh_size", True),
        case(b, "Same household re-sent with a new household ID and one answer changed", lambda f: f.index >= 0,
             resend_changed(True), "DUP_", True),
    ]
    out = ["| Case | Records changed | Flagged by the target rule | Expected | Outcome | Other flags on changed records | Flags on unchanged records |",
           "|---|---:|---:|---|---|---:|---:|"]
    for name, n, hit, expect, other, untouched in cases:
        ok = (hit == n) if expect else (hit == 0)
        outcome = "As expected" if ok else ("Missed" if expect else "False flags")
        out.append(f"| {name} | {n} | {hit} | {'Flag' if expect else 'No flag'} | {outcome} | {other} | {untouched} |")
        print(f"{name}: changed={n} flagged={hit} expect={'flag' if expect else 'none'} -> {outcome}; other={other} untouched={untouched}")
    return out


if __name__ == "__main__":
    lines = ["# Robustness evaluation", "",
             f"Run {pd.Timestamp.now():%Y-%m-%d %H:%M}, rules from `config/rules.yaml` ({len(RULESET)} enabled).", "",
             "## Part A: independently generated surveys (record-level confusion matrix)", ""]
    lines += part_a()
    lines += ["", "## Part B: controlled changes to 1,000 clean records", ""]
    lines += part_b()
    out = ROOT / "reports" / "robustness.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nwrote {out}")
