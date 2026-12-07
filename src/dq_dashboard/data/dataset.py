"""SurveyDataset: the common internal structure every loader produces."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from types import MappingProxyType

import pandas as pd

from ..domain import Enumerator, Region, Submission

UNKNOWN = "Unknown"


@dataclass(frozen=True)
class ColumnMap:
    """Names of the key columns in a survey export.

    The defaults match the synthetic dataset. Other surveys can override them
    (later this will come from the ``columns:`` section of rules.yaml).
    """

    record_id: str = "record_id"
    enumerator_id: str = "enumerator_id"
    region: str = "region"
    district: str = "district"
    start_time: str = "start_time"
    end_time: str = "end_time"
    #: when the record reached the server (optional; used by the timeliness check)
    submitted_at: str = "submitted_at"

    @classmethod
    def from_dict(cls, mapping: Mapping[str, str]) -> ColumnMap:
        known = {f.name for f in fields(cls)}
        unknown = set(mapping) - known
        if unknown:
            raise ValueError(f"Unknown column roles: {sorted(unknown)}; expected {sorted(known)}")
        return cls(**mapping)


class SurveyDataset:
    """Survey records loaded from any supported format, plus metadata about the source.

    ``frame`` is the working table that the validation engine reads. Treat it as read-only.
    """

    def __init__(self, frame: pd.DataFrame, *, source_name: str, source_format: str,
                 columns: ColumnMap | None = None,
                 variable_labels: Mapping[str, str] | None = None,
                 value_labels: Mapping[str, Mapping] | None = None,
                 warnings: list[str] | None = None) -> None:
        self._frame = frame
        self._source_name = source_name
        self._source_format = source_format
        self._columns = columns or ColumnMap()
        self._variable_labels = {k: v for k, v in (variable_labels or {}).items() if v}
        self._value_labels = dict(value_labels or {})
        self._warnings = tuple(warnings or ())

    # ------------------------------------------------------------------ properties
    @property
    def frame(self) -> pd.DataFrame:
        return self._frame

    @property
    def source_name(self) -> str:
        return self._source_name

    @property
    def source_format(self) -> str:
        return self._source_format

    @property
    def columns(self) -> ColumnMap:
        return self._columns

    @property
    def variable_labels(self) -> Mapping[str, str]:
        return MappingProxyType(self._variable_labels)

    @property
    def value_labels(self) -> Mapping[str, Mapping]:
        return MappingProxyType(self._value_labels)

    @property
    def warnings(self) -> tuple[str, ...]:
        """Non-fatal problems found while loading (for example unparseable dates)."""
        return self._warnings

    @property
    def record_ids(self) -> pd.Series:
        return self._frame[self._columns.record_id]

    # ------------------------------------------------------------------ queries
    def __len__(self) -> int:
        return len(self._frame)

    def __repr__(self) -> str:
        return (f"SurveyDataset({self._source_name!r}, format={self._source_format}, "
                f"records={len(self)}, columns={self._frame.shape[1]})")

    def subset(self, mask: pd.Series) -> SurveyDataset:
        """A new dataset holding only the rows where ``mask`` is True (same metadata)."""
        return SurveyDataset(
            self._frame[mask.to_numpy()].reset_index(drop=True),
            source_name=self._source_name, source_format=self._source_format,
            columns=self._columns, variable_labels=self._variable_labels,
            value_labels=self._value_labels, warnings=list(self._warnings))

    def has_column(self, column: str) -> bool:
        return column in self._frame.columns

    def label_for(self, column: str) -> str:
        """Human-readable label for a column (the Stata variable label if there is one)."""
        return self._variable_labels.get(column, column)

    def submissions(self) -> Iterator[Submission]:
        cols = self._columns
        for row in self._frame.to_dict("records"):
            yield Submission.from_row(row, cols)

    def build_hierarchy(self) -> dict[str, Region]:
        """Group submissions into Region → Enumerator → Submission objects.

        Records with no region or enumerator go under ``"Unknown"``. An enumerator is
        assigned to the region of their first submission.
        """
        regions: dict[str, Region] = {}
        enumerators: dict[str, Enumerator] = {}
        for sub in self.submissions():
            enum_id = sub.enumerator_id or UNKNOWN
            if enum_id not in enumerators:
                region_name = sub.region or UNKNOWN
                region = regions.setdefault(region_name, Region(region_name))
                enumerators[enum_id] = Enumerator(enum_id, region=region_name)
                region.add_enumerator(enumerators[enum_id])
            if sub.enumerator_id is None:
                sub = Submission(sub.record_id, UNKNOWN, sub.region, sub.district,
                                 sub.start_time, sub.end_time, sub.answers)
            enumerators[enum_id].add_submission(sub)
        return dict(sorted(regions.items()))
