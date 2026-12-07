"""Measure detection performance against the synthetic answer key."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .engine import ValidationResult

TARGET_RECALL = 0.90
# rule types that report under a different answer-key category
RULE_CATEGORY = {"isolation_forest": "outlier"}
TARGET_FALSE_FLAG_RATE = 0.05


@dataclass
class EvaluationReport:
    per_category: pd.DataFrame        # category, planted, detected, recall
    clean_records: int
    false_flags: int
    seconds: float
    not_evaluated: list[str]          # planted categories no rule in this run covers

    @property
    def planted(self) -> int:
        return int(self.per_category["planted"].sum())

    @property
    def detected(self) -> int:
        return int(self.per_category["detected"].sum())

    @property
    def recall(self) -> float:
        return self.detected / self.planted if self.planted else 0.0

    @property
    def false_flag_rate(self) -> float:
        return self.false_flags / self.clean_records if self.clean_records else 0.0

    def passes_targets(self) -> bool:
        return (self.recall >= TARGET_RECALL
                and self.false_flag_rate <= TARGET_FALSE_FLAG_RATE
                and bool((self.per_category["detected"] > 0).all()))

    def summary(self) -> str:
        lines = [f"{'Category':<13}{'Planted':>8}{'Found':>8}{'Recall':>9}"]
        for r in self.per_category.itertuples():
            lines.append(f"{r.category:<13}{r.planted:>8}{r.detected:>8}{r.recall:>9.1%}")
        lines.append(f"{'TOTAL':<13}{self.planted:>8}{self.detected:>8}{self.recall:>9.1%}"
                     f"   (target >= {TARGET_RECALL:.0%})")
        lines.append(f"False flags: {self.false_flags} of {self.clean_records:,} clean records "
                     f"= {self.false_flag_rate:.2%}   (target <= {TARGET_FALSE_FLAG_RATE:.0%})")
        lines.append(f"Validation time: {self.seconds:.2f}s")
        if self.not_evaluated:
            lines.append(f"Not evaluated yet (no rule covers them): {', '.join(self.not_evaluated)}")
        lines.append("RESULT: " + ("PASS" if self.passes_targets() else "FAIL"))
        return "\n".join(lines)


class DetectionEvaluator:
    """Compares a ValidationResult with the answer key from the data generator.

    A planted error counts as detected when its record has at least one issue of the
    same category. A clean record (one with no planted error) that receives any issue
    is a false flag.
    """

    def __init__(self, answer_key: pd.DataFrame) -> None:
        required = {"record_id", "category"}
        if not required <= set(answer_key.columns):
            raise ValueError(f"answer key needs columns {sorted(required)}")
        self._key = answer_key

    @classmethod
    def from_csv(cls, path) -> DetectionEvaluator:
        return cls(pd.read_csv(path))

    def evaluate(self, result: ValidationResult) -> EvaluationReport:
        covered = sorted({RULE_CATEGORY.get(r.rule_type, r.rule_type) for r in result.rules_run})
        key = self._key[self._key["category"].isin(covered)]
        not_evaluated = sorted(set(self._key["category"]) - set(covered))

        issues = result.issues_frame
        found = set(zip(issues["record_id"],
                        issues["rule_type"].map(lambda t: RULE_CATEGORY.get(t, t))))
        hit = [(rid, cat) in found for rid, cat in zip(key["record_id"], key["category"])]
        per_cat = (key.assign(detected=hit)
                   .groupby("category")
                   .agg(planted=("record_id", "size"), detected=("detected", "sum"))
                   .reset_index())
        per_cat["recall"] = per_cat["detected"] / per_cat["planted"]

        all_ids = set(result.dataset.record_ids)
        clean = all_ids - set(self._key["record_id"])
        false_flags = len(clean & result.flagged_record_ids)
        return EvaluationReport(per_cat, len(clean), false_flags, result.total_seconds,
                                not_evaluated)
