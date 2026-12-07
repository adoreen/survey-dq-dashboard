"""The five concrete rule types named in the proposal."""

from __future__ import annotations

import ast
from typing import Any

import pandas as pd

from ..exceptions import RuleConfigError
from .base import Issue, Severity, ValidationRule, fmt


def _number(value: Any, what: str, rule_id: str) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise RuleConfigError(f"Rule '{rule_id}': {what} must be a number, got {value!r}") from None


def _as_list(value: Any, what: str, rule_id: str) -> list:
    items = [value] if isinstance(value, (str, int, float)) else list(value or [])
    if not items:
        raise RuleConfigError(f"Rule '{rule_id}': {what} must not be empty")
    return items


# --------------------------------------------------------------------------- range
class RangeRule(ValidationRule):
    """A numeric answer must lie between ``min`` and ``max`` (inclusive).

    Text in a numeric field (for example ``"thirty"``) is also reported.
    """

    rule_type = "range"
    default_severity = Severity.MAJOR

    def __init__(self, rule_id, *, field: str, min: float | None = None,  # noqa: A002
                 max: float | None = None, **kwargs) -> None:  # noqa: A002
        super().__init__(rule_id, **kwargs)
        self._field = field
        self._min = _number(min, "min", self.rule_id)
        self._max = _number(max, "max", self.rule_id)
        if self._min is None and self._max is None:
            raise RuleConfigError(f"Rule '{self.rule_id}': give min, max or both")
        if self._min is not None and self._max is not None and self._min > self._max:
            raise RuleConfigError(f"Rule '{self.rule_id}': min ({min}) is greater than max ({max})")

    def required_columns(self, dataset):
        return [self._field]

    def _bounds(self) -> str:
        if self._min is None:
            return f"at most {fmt(self._max)}"
        if self._max is None:
            return f"at least {fmt(self._min)}"
        return f"{fmt(self._min)}–{fmt(self._max)}"

    def _default_description(self):
        return f"{self._field}: {self._bounds()}"

    def validate(self, dataset):
        raw = dataset.frame[self._field]
        values = pd.to_numeric(raw, errors="coerce")
        not_number = raw.notna() & values.isna()
        too_low = values < self._min if self._min is not None else False
        too_high = values > self._max if self._max is not None else False
        mask = not_number | too_low | too_high

        label = dataset.label_for(self._field)
        messages = [
            f"{label} = {v!r} is not a number" if isinstance(v, str)
            else f"{label} = {fmt(v)} is outside the allowed range {self._bounds()}"
            for v in raw[mask]
        ]
        return self._issues(dataset, mask, self._field, messages)


# --------------------------------------------------------------------------- missing
class MissingValueRule(ValidationRule):
    """Each listed field must have an answer. One issue per blank field."""

    rule_type = "missing"
    default_severity = Severity.MAJOR

    def __init__(self, rule_id, *, fields: list[str] | str, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._fields = [str(f) for f in _as_list(fields, "fields", self.rule_id)]

    def required_columns(self, dataset):
        return list(self._fields)

    def _default_description(self):
        return f"required: {', '.join(self._fields)}"

    def validate(self, dataset):
        issues: list[Issue] = []
        for field in self._fields:
            mask = dataset.frame[field].isna()
            label = dataset.label_for(field)
            issues += self._issues(dataset, mask, field,
                                   (f"{label} is blank" for _ in range(int(mask.sum()))))
        return issues


# --------------------------------------------------------------------------- consistency
class ConsistencyRule(ValidationRule):
    """Two or more answers must agree, written as a pandas expression.

    ``check`` must be true for every record where ``when`` is true (or for every record
    if ``when`` is omitted). Records with a blank in any field the rule uses are skipped,
    because blanks are the job of MissingValueRule. Example::

        check: resp_age >= 18
        when:  marital_status != 'Never married'
    """

    rule_type = "consistency"
    default_severity = Severity.MAJOR

    def __init__(self, rule_id, *, check: str, when: str | None = None,
                 field: str | None = None, message: str | None = None, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._check = self._parse(check, "check")
        self._when = self._parse(when, "when") if when else None
        self._columns = self._names(self._check) + [
            n for n in self._names(self._when or "") if n not in self._names(self._check)]
        self._field = field or self._columns[0]
        self._message = message

    def _parse(self, expr: str, what: str) -> str:
        if not isinstance(expr, str) or not expr.strip():
            raise RuleConfigError(f"Rule '{self.rule_id}': '{what}' must be an expression")
        try:
            ast.parse(expr, mode="eval")
        except SyntaxError as exc:
            raise RuleConfigError(f"Rule '{self.rule_id}': invalid {what} expression "
                                  f"'{expr}': {exc.msg}") from None
        return expr.strip()

    @staticmethod
    def _names(expr: str) -> list[str]:
        """Column names used in an expression, in order of first use.

        Uses Python's parser, so quoted text and method names are not mistaken for columns.
        """
        if not expr:
            return []
        nodes = sorted((n for n in ast.walk(ast.parse(expr, mode="eval"))
                        if isinstance(n, ast.Name)), key=lambda n: n.col_offset)
        return list(dict.fromkeys(n.id for n in nodes))

    def required_columns(self, dataset):
        return list(self._columns)

    def _default_description(self):
        return f"{self._check}" + (f" when {self._when}" if self._when else "")

    def _evaluate(self, frame: pd.DataFrame, expr: str) -> pd.Series:
        try:
            result = frame.eval(expr, engine="python")
        except Exception as exc:  # noqa: BLE001 - any evaluation failure is a config problem
            raise RuleConfigError(f"Rule '{self.rule_id}': cannot evaluate '{expr}': {exc}") from exc
        if not isinstance(result, pd.Series):
            raise RuleConfigError(f"Rule '{self.rule_id}': '{expr}' does not compare any columns")
        return result.fillna(False).astype(bool)

    def validate(self, dataset):
        frame = dataset.frame
        complete = frame[self._columns].notna().all(axis=1)
        applies = self._evaluate(frame, self._when) if self._when else True
        mask = complete & applies & ~self._evaluate(frame, self._check)

        if self._message:
            messages = (self._message for _ in range(int(mask.sum())))
        else:
            rows = frame.loc[mask, self._columns]
            what = self._description or f"Failed: {self._check}"
            messages = (f"{what} ("
                        + ", ".join(f"{c} = {fmt(v)}" for c, v in zip(self._columns, row)) + ")"
                        for row in rows.itertuples(index=False))
        return self._issues(dataset, mask, self._field, messages)


# --------------------------------------------------------------------------- skip logic
def _norm(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


class SkipLogicRule(ValidationRule):
    """A follow-up question is answered only when its gate question opens it.

    If ``gate`` is one of ``values``, ``follow_up`` must be answered; otherwise it must be
    blank. Records with a blank gate are skipped (MissingValueRule covers those).
    """

    rule_type = "skip_logic"
    default_severity = Severity.MINOR

    def __init__(self, rule_id, *, gate: str, follow_up: str, values: Any, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._gate = gate
        self._follow_up = follow_up
        self._values = [_norm(v) for v in _as_list(values, "values", self.rule_id)]

    def required_columns(self, dataset):
        return [self._gate, self._follow_up]

    def _default_description(self):
        return f"{self._follow_up} only when {self._gate} in {self._values}"

    def validate(self, dataset):
        frame = dataset.frame
        gate = frame[self._gate]
        known = gate.notna()
        opens = known & gate.map(_norm).isin(self._values)
        answered = frame[self._follow_up].notna()

        g, f = dataset.label_for(self._gate), dataset.label_for(self._follow_up)
        blank = opens & ~answered
        should_skip = known & ~opens & answered
        issues = self._issues(dataset, blank, self._follow_up,
                              (f"{f} is blank although {g} = {_norm(v)}" for v in gate[blank]))
        issues += self._issues(
            dataset, should_skip, self._follow_up,
            (f"{f} = {fmt(a)} should have been skipped because {g} = {_norm(v)}"
             for v, a in zip(gate[should_skip], frame.loc[should_skip, self._follow_up])))
        return issues


# --------------------------------------------------------------------------- duration
class DurationRule(ValidationRule):
    """Interview length (end minus start) must be between ``min_minutes`` and ``max_minutes``.

    End times before start times are always reported. Records with a blank time are skipped.
    """

    rule_type = "duration"
    default_severity = Severity.CRITICAL

    def __init__(self, rule_id, *, min_minutes: float | None = None,
                 max_minutes: float | None = None, start: str | None = None,
                 end: str | None = None, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._min = _number(min_minutes, "min_minutes", self.rule_id)
        self._max = _number(max_minutes, "max_minutes", self.rule_id)
        if self._min is not None and self._max is not None and self._min > self._max:
            raise RuleConfigError(f"Rule '{self.rule_id}': min_minutes is greater than max_minutes")
        self._start, self._end = start, end

    def _cols(self, dataset) -> tuple[str, str]:
        return (self._start or dataset.columns.start_time, self._end or dataset.columns.end_time)

    def required_columns(self, dataset):
        return list(self._cols(dataset))

    def _default_description(self):
        return f"interview length {fmt(self._min or 0)}-{fmt(self._max or float('inf'))} minutes"

    def validate(self, dataset):
        start_col, end_col = self._cols(dataset)
        start = pd.to_datetime(dataset.frame[start_col], errors="coerce")
        end = pd.to_datetime(dataset.frame[end_col], errors="coerce")
        minutes = (end - start).dt.total_seconds() / 60

        negative = minutes < 0
        short = (minutes >= 0) & (minutes < self._min) if self._min is not None else False
        long = minutes > self._max if self._max is not None else False
        mask = negative | short | long

        def describe(m: float) -> str:
            if m < 0:
                return f"Interview ends {fmt(round(-m))} minutes before it starts"
            if self._min is not None and m < self._min:
                return f"Interview took {fmt(round(m, 1))} minutes (minimum {fmt(self._min)})"
            return f"Interview took {fmt(round(m, 1))} minutes (maximum {fmt(self._max)})"

        return self._issues(dataset, mask, end_col, (describe(m) for m in minutes[mask]))


# --------------------------------------------------------------------------- timeliness
class TimelinessRule(ValidationRule):
    """A submission must reach the server within ``max_hours`` of the interview ending.

    Late uploads delay supervision: by the time a problem is seen, the team may have
    left the area. A record received *before* its interview ended is also reported,
    because one of the two clocks must be wrong. Records with a blank time are skipped.
    """

    rule_type = "timeliness"
    default_severity = Severity.MINOR

    def __init__(self, rule_id, *, max_hours: float, submitted: str | None = None,
                 end: str | None = None, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._max = _number(max_hours, "max_hours", self.rule_id)
        if self._max is None or self._max <= 0:
            raise RuleConfigError(f"Rule '{self.rule_id}': max_hours must be greater than 0")
        self._submitted, self._end = submitted, end

    def _cols(self, dataset) -> tuple[str, str]:
        return (self._end or dataset.columns.end_time,
                self._submitted or dataset.columns.submitted_at)

    def required_columns(self, dataset):
        return list(self._cols(dataset))

    def _default_description(self):
        return f"uploaded within {fmt(self._max)} hours of the interview"

    def validate(self, dataset):
        end_col, sub_col = self._cols(dataset)
        end = pd.to_datetime(dataset.frame[end_col], errors="coerce")
        received = pd.to_datetime(dataset.frame[sub_col], errors="coerce")
        hours = (received - end).dt.total_seconds() / 3600
        mask = (hours < 0) | (hours > self._max)

        def describe(h: float) -> str:
            if h < 0:
                return f"Received {fmt(round(-h, 1))} hours before the interview ended"
            if h >= 96:  # past four days, days read better than hours
                return f"Uploaded {fmt(round(h / 24, 1))} days after the interview (limit {fmt(self._max)} hours)"
            return f"Uploaded {fmt(round(h, 1))} hours after the interview (limit {fmt(self._max)} hours)"

        return self._issues(dataset, mask, sub_col, (describe(h) for h in hours[mask]))
