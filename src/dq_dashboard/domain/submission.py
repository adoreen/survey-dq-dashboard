"""A single survey submission (one interview)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Any

import pandas as pd


def _clean(value: Any) -> Any:
    """Normalise pandas missing markers (NaN, NaT, pd.NA) to ``None``."""
    try:
        return None if pd.isna(value) else value
    except (TypeError, ValueError):  # lists, dicts and other non-scalars
        return value


class Submission:
    """One interview record. Attributes are read-only once created."""

    def __init__(self, record_id: str, enumerator_id: str | None, region: str | None,
                 district: str | None = None, start_time: datetime | None = None,
                 end_time: datetime | None = None,
                 answers: Mapping[str, Any] | None = None) -> None:
        if not record_id:
            raise ValueError("record_id is required")
        self.__record_id = str(record_id)
        self.__enumerator_id = _clean(enumerator_id)
        self.__region = _clean(region)
        self.__district = _clean(district)
        self.__start_time = _clean(start_time)
        self.__end_time = _clean(end_time)
        self.__answers = MappingProxyType({k: _clean(v) for k, v in (answers or {}).items()})

    @classmethod
    def from_row(cls, row: Mapping[str, Any], columns) -> Submission:
        """Build a submission from one data row, using a :class:`ColumnMap` for key fields."""
        return cls(
            record_id=row[columns.record_id],
            enumerator_id=row.get(columns.enumerator_id),
            region=row.get(columns.region),
            district=row.get(columns.district),
            start_time=row.get(columns.start_time),
            end_time=row.get(columns.end_time),
            answers=row,
        )

    # ------------------------------------------------------------------ properties
    @property
    def record_id(self) -> str:
        return self.__record_id

    @property
    def enumerator_id(self) -> str | None:
        return self.__enumerator_id

    @property
    def region(self) -> str | None:
        return self.__region

    @property
    def district(self) -> str | None:
        return self.__district

    @property
    def start_time(self) -> datetime | None:
        return self.__start_time

    @property
    def end_time(self) -> datetime | None:
        return self.__end_time

    @property
    def answers(self) -> Mapping[str, Any]:
        """Read-only view of every answer in the record."""
        return self.__answers

    @property
    def duration_minutes(self) -> float | None:
        """Interview length in minutes; negative if the end time is before the start time."""
        if self.__start_time is None or self.__end_time is None:
            return None
        return (self.__end_time - self.__start_time).total_seconds() / 60

    # ------------------------------------------------------------------ queries
    def get(self, field: str, default: Any = None) -> Any:
        value = self.__answers.get(field)
        return default if value is None else value

    def is_missing(self, field: str) -> bool:
        return self.__answers.get(field) is None

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Submission) and other.record_id == self.record_id

    def __hash__(self) -> int:
        return hash(self.__record_id)

    def __repr__(self) -> str:
        return f"Submission({self.__record_id!r}, enumerator={self.__enumerator_id!r})"
