"""Dashboard filters: narrow a validation run to a slice and re-score it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from ..analytics import QualityReport, QualityScorer, ValidationResult


@dataclass
class Filters:
    """Empty lists mean 'no restriction'."""

    regions: list[str] = field(default_factory=list)
    enumerators: list[str] = field(default_factory=list)
    date_range: tuple[date, date] | None = None
    check_types: list[str] = field(default_factory=list)
    severities: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return bool(self.regions or self.enumerators or self.date_range
                    or self.check_types or self.severities)


def apply_filters(result: ValidationResult, filters: Filters,
                  scorer: QualityScorer | None = None) -> QualityReport:
    """Keep the matching records and issues, then score that slice.

    Region, enumerator and date filters choose records. Check-type and severity filters
    choose which issues count, so the scores then reflect only the selected checks.
    """
    dataset, cols = result.dataset, result.dataset.columns
    frame = dataset.frame
    keep = pd.Series(True, index=frame.index)
    if filters.regions and cols.region in frame:
        keep &= frame[cols.region].astype(str).isin(filters.regions)
    if filters.enumerators and cols.enumerator_id in frame:
        keep &= frame[cols.enumerator_id].astype(str).isin(filters.enumerators)
    if filters.date_range and cols.start_time in frame:
        start, end = filters.date_range
        day = pd.to_datetime(frame[cols.start_time], errors="coerce").dt.date
        keep &= day.between(start, end).fillna(False).astype(bool)

    subset = dataset.subset(keep)
    kept_ids = set(subset.record_ids)
    issues = [i for i in result.issues
              if i.record_id in kept_ids
              and (not filters.check_types or i.rule_type in filters.check_types)
              and (not filters.severities or i.severity.value in filters.severities)]
    sliced = ValidationResult(subset, issues, result.rules_run, result.skipped_rules, result.timings)
    return (scorer or QualityScorer()).score(sliced)
