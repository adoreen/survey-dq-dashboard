"""ValidationEngine runs every rule over a dataset and collects the issues."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property

import pandas as pd

from ..data import SurveyDataset
from ..exceptions import RuleConfigError
from ..rules import Issue, RuleFactory, RuleSet, ValidationRule

ISSUE_COLUMNS = ["record_id", "rule_id", "rule_type", "field", "severity", "message"]


@dataclass
class ValidationResult:
    """Issues found in one dataset, plus which rules ran or were skipped."""

    dataset: SurveyDataset
    issues: list[Issue]
    rules_run: list[ValidationRule]
    skipped_rules: dict[str, str] = field(default_factory=dict)
    timings: dict[str, float] = field(default_factory=dict)

    @cached_property
    def issues_frame(self) -> pd.DataFrame:
        frame = pd.DataFrame(
            [(i.record_id, i.rule_id, i.rule_type, i.field, i.severity.value, i.message)
             for i in self.issues], columns=ISSUE_COLUMNS)
        return frame

    @cached_property
    def flagged_record_ids(self) -> set[str]:
        return {i.record_id for i in self.issues}

    @property
    def n_records(self) -> int:
        return len(self.dataset)

    @property
    def flag_rate(self) -> float:
        return len(self.flagged_record_ids) / self.n_records if self.n_records else 0.0

    @property
    def total_seconds(self) -> float:
        return sum(self.timings.values())

    def counts_by(self, column: str) -> pd.Series:
        """Number of issues per value of ``column`` (e.g. 'rule_type', 'severity')."""
        return self.issues_frame[column].value_counts()

    def issues_for(self, record_id: str) -> list[Issue]:
        return [i for i in self.issues if i.record_id == record_id]

    def summary(self) -> str:
        lines = [f"{len(self.issues):,} issues in {len(self.flagged_record_ids):,} of "
                 f"{self.n_records:,} records ({self.flag_rate:.1%}) "
                 f"- {len(self.rules_run)} rules in {self.total_seconds:.2f}s"]
        for rule_type, n in self.counts_by("rule_type").items():
            lines.append(f"  {rule_type:<12}{n:>6,}")
        for rule_id, reason in self.skipped_rules.items():
            lines.append(f"  skipped {rule_id}: {reason}")
        return "\n".join(lines)


class ValidationEngine:
    """Runs a collection of rules. It relies only on the ValidationRule interface."""

    def __init__(self, rules: Iterable[ValidationRule]) -> None:
        self._rules = list(rules)
        ids = [r.rule_id for r in self._rules]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise RuleConfigError(f"Duplicate rule ids: {dupes}")

    @classmethod
    def from_ruleset(cls, ruleset: RuleSet) -> ValidationEngine:
        return cls(ruleset.rules)

    @classmethod
    def from_config(cls, path) -> ValidationEngine:
        return cls(RuleFactory.load(path).rules)

    @property
    def rules(self) -> tuple[ValidationRule, ...]:
        return tuple(self._rules)

    def run(self, dataset: SurveyDataset) -> ValidationResult:
        """Apply every rule. Rules whose columns are absent are skipped, not fatal."""
        issues: list[Issue] = []
        ran: list[ValidationRule] = []
        skipped: dict[str, str] = {}
        timings: dict[str, float] = {}
        for rule in self._rules:
            missing = rule.missing_columns(dataset)
            if missing:
                skipped[rule.rule_id] = f"column(s) not in data: {', '.join(missing)}"
                continue
            t0 = time.perf_counter()
            try:
                found = rule.validate(dataset)
            except RuleConfigError as exc:
                skipped[rule.rule_id] = f"configuration error: {exc}"
                continue
            timings[rule.rule_id] = time.perf_counter() - t0
            issues.extend(found)
            ran.append(rule)
        return ValidationResult(dataset, issues, ran, skipped, timings)
