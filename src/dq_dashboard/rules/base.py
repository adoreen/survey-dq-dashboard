"""Issue, Severity and the abstract ValidationRule that every rule type extends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, ClassVar

import pandas as pd

from ..exceptions import RuleConfigError

if TYPE_CHECKING:
    from ..data import SurveyDataset


class Severity(str, Enum):
    """How serious an issue is. The weight feeds the quality scores."""

    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"

    @property
    def weight(self) -> int:
        return {"critical": 3, "major": 2, "minor": 1}[self.value]

    @classmethod
    def parse(cls, value: Any) -> Severity:
        if isinstance(value, cls):  # str() of a str-Enum is "Severity.X" on Python 3.11+
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError:
            allowed = ", ".join(s.value for s in cls)
            raise RuleConfigError(f"Unknown severity '{value}'; use one of: {allowed}") from None


@dataclass(frozen=True)
class Issue:
    """One problem found in one record."""

    record_id: str
    rule_id: str
    rule_type: str
    field: str
    severity: Severity
    message: str


def fmt(value: Any) -> str:
    """Show 34.0 as 34 and 1500000.0 as 1,500,000 in messages."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and abs(value) >= 10_000:
        return f"{value:,}"
    return str(value)


class ValidationRule(ABC):
    """Base class for all rules.

    Subclasses set ``rule_type`` and implement ``required_columns()`` and ``validate()``.
    The engine only ever calls those two methods, so it never needs to know which
    concrete rule it is running.
    """

    rule_type: ClassVar[str] = ""
    default_severity: ClassVar[Severity] = Severity.MAJOR

    def __init__(self, rule_id: str, *, severity: str | Severity | None = None,
                 description: str | None = None) -> None:
        if not rule_id or not str(rule_id).strip():
            raise RuleConfigError(f"{type(self).__name__} needs an id")
        self._rule_id = str(rule_id).strip()
        self._severity = Severity.parse(severity) if severity is not None else self.default_severity
        self._description = description

    # ------------------------------------------------------------------ properties
    @property
    def rule_id(self) -> str:
        return self._rule_id

    @property
    def severity(self) -> Severity:
        return self._severity

    @property
    def description(self) -> str:
        return self._description or self._default_description()

    # ------------------------------------------------------------------ interface
    @abstractmethod
    def required_columns(self, dataset: SurveyDataset) -> list[str]:
        """Columns that must exist in the data for this rule to run."""

    @abstractmethod
    def validate(self, dataset: SurveyDataset) -> list[Issue]:
        """Check every record and return one Issue per problem found."""

    def missing_columns(self, dataset: SurveyDataset) -> list[str]:
        return [c for c in self.required_columns(dataset) if not dataset.has_column(c)]

    # ------------------------------------------------------------------ helpers
    def _default_description(self) -> str:
        return f"{self.rule_type} rule"

    def _issues(self, dataset: SurveyDataset, mask: pd.Series, field: str,
                messages: Iterable[str]) -> list[Issue]:
        """Turn a boolean mask of failing rows into Issues (messages align with True rows)."""
        ids = dataset.record_ids[mask.fillna(False).astype(bool)]
        return [Issue(rid, self._rule_id, self.rule_type, field, self._severity, msg)
                for rid, msg in zip(ids, messages)]

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._rule_id!r}, severity={self._severity.value})"
