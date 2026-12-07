"""QualityScorer: turns issues into 0-100 quality scores for records, enumerators and regions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from ..domain import Region
from ..rules import Severity
from .engine import ValidationResult

#: points deducted from a record's 100 for each issue, by severity
DEFAULT_PENALTIES: dict[Severity, float] = {
    Severity.CRITICAL: 50, Severity.MAJOR: 25, Severity.MINOR: 10,
}
UNKNOWN = "Unknown"


@dataclass
class QualityReport:
    """Scores at three levels. Every table is sorted worst-first."""

    records: pd.DataFrame       # record_id, enumerator_id, region, district, start_time, n_issues, penalty, score
    enumerators: pd.DataFrame   # enumerator_id, region, submissions, flagged, flag_rate, issues, issues_per_100, median_minutes, score, rank
    regions: pd.DataFrame       # region, enumerators, submissions, flagged, flag_rate, issues, score
    result: ValidationResult

    @property
    def overall_score(self) -> float:
        return float(self.records["score"].mean()) if len(self.records) else 100.0

    def weakest_enumerators(self, n: int = 3) -> list[str]:
        return self.enumerators["enumerator_id"].head(n).tolist()

    def build_hierarchy(self) -> dict[str, Region]:
        """Region → Enumerator objects with their quality_score set from this report."""
        regions = self.result.dataset.build_hierarchy()
        enum_scores = self.enumerators.set_index("enumerator_id")["score"]
        region_scores = self.regions.set_index("region")["score"]
        for name, region in regions.items():
            region.quality_score = region_scores.get(name)
            for enumerator in region.enumerators:
                enumerator.quality_score = enum_scores.get(enumerator.enumerator_id)
        return regions


class QualityScorer:
    """Scores data quality.

    * Record score: 100 minus a penalty per issue (critical 50, major 25, minor 10),
      never below 0.
    * Enumerator and region scores: the average record score of their submissions, so
      a unit with no issues scores 100.
    """

    def __init__(self, penalties: Mapping[Severity | str, float] | None = None) -> None:
        merged = dict(DEFAULT_PENALTIES)
        for key, value in (penalties or {}).items():
            if float(value) < 0:
                raise ValueError("penalties must not be negative")
            merged[Severity.parse(key) if not isinstance(key, Severity) else key] = float(value)
        self._penalties = merged

    @property
    def penalties(self) -> dict[Severity, float]:
        return dict(self._penalties)

    def score(self, result: ValidationResult) -> QualityReport:
        records = self._record_scores(result)
        enumerators = self._unit_scores(records, ["enumerator_id", "region"])
        enumerators = enumerators.join(
            records.groupby("enumerator_id")["minutes"].median().rename("median_minutes"),
            on="enumerator_id")
        enumerators["rank"] = range(1, len(enumerators) + 1)
        regions = self._unit_scores(records, ["region"])
        regions.insert(1, "enumerators",
                       regions["region"].map(records.groupby("region")["enumerator_id"].nunique()))
        return QualityReport(records.drop(columns="minutes"), enumerators, regions, result)

    # ------------------------------------------------------------------ steps
    def _record_scores(self, result: ValidationResult) -> pd.DataFrame:
        dataset, cols = result.dataset, result.dataset.columns
        frame = dataset.frame

        def column(name: str, default=UNKNOWN) -> pd.Series:
            if name in frame.columns:
                return frame[name].fillna(default) if default is not None else frame[name]
            return pd.Series(default, index=frame.index)

        records = pd.DataFrame({
            "record_id": dataset.record_ids,
            "enumerator_id": column(cols.enumerator_id).astype(str),
            "region": column(cols.region).astype(str),
            "district": column(cols.district).astype(str),
            "start_time": column(cols.start_time, None),
        })
        if cols.start_time in frame.columns and cols.end_time in frame.columns:
            records["minutes"] = (pd.to_datetime(frame[cols.end_time], errors="coerce")
                                  - pd.to_datetime(frame[cols.start_time], errors="coerce")
                                  ).dt.total_seconds() / 60
        else:
            records["minutes"] = float("nan")

        issues = result.issues_frame
        weights = {s.value: p for s, p in self._penalties.items()}
        per_record = (issues.assign(penalty=issues["severity"].map(weights))
                      .groupby("record_id")
                      .agg(n_issues=("rule_id", "size"), penalty=("penalty", "sum")))
        records = records.join(per_record, on="record_id")
        records[["n_issues", "penalty"]] = records[["n_issues", "penalty"]].fillna(0)
        records["n_issues"] = records["n_issues"].astype(int)
        records["score"] = (100 - records["penalty"]).clip(lower=0)
        return records

    @staticmethod
    def _unit_scores(records: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
        grouped = records.groupby(keys[0])
        table = grouped.agg(
            submissions=("record_id", "size"),
            flagged=("n_issues", lambda s: int((s > 0).sum())),
            issues=("n_issues", "sum"),
            score=("score", "mean"),
        )
        if len(keys) > 1:  # an enumerator's region is the one they submitted from most
            table.insert(0, keys[1], grouped[keys[1]].agg(lambda s: s.mode().iat[0]))
        table["flag_rate"] = table["flagged"] / table["submissions"]
        table["issues_per_100"] = 100 * table["issues"] / table["submissions"]
        table["score"] = table["score"].round(1)
        return table.sort_values(["score", "flag_rate"], ascending=[True, False]).reset_index()
