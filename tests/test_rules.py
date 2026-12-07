"""Unit tests for the five rule types (pass case, fail case, edge cases)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from dq_dashboard.data import SurveyDataset
from dq_dashboard.exceptions import RuleConfigError
from dq_dashboard.rules import (
    ConsistencyRule, DurationRule, Issue, MissingValueRule, RangeRule, Severity, SkipLogicRule,
    ValidationRule,
)


def ds(**columns) -> SurveyDataset:
    n = len(next(iter(columns.values())))
    frame = pd.DataFrame({"record_id": [f"R{i + 1}" for i in range(n)], **columns})
    return SurveyDataset(frame, source_name="test", source_format="test",
                         variable_labels={"age": "Age (years)"})


def flagged(rule: ValidationRule, dataset: SurveyDataset) -> list[str]:
    return [i.record_id for i in rule.validate(dataset)]


# ---------------------------------------------------------------- base class
def test_rule_base_is_abstract():
    with pytest.raises(TypeError):
        ValidationRule("x")


def test_severity_defaults_and_parsing():
    assert RangeRule("r", field="a", max=1).severity is Severity.MAJOR
    assert SkipLogicRule("s", gate="g", follow_up="f", values="Yes").severity is Severity.MINOR
    assert DurationRule("d", min_minutes=1).severity is Severity.CRITICAL
    assert RangeRule("r", field="a", max=1, severity="Critical").severity is Severity.CRITICAL
    assert Severity.CRITICAL.weight > Severity.MAJOR.weight > Severity.MINOR.weight
    with pytest.raises(RuleConfigError, match="Unknown severity"):
        RangeRule("r", field="a", max=1, severity="urgent")


def test_rule_needs_id():
    with pytest.raises(RuleConfigError):
        RangeRule(" ", field="a", max=1)


def test_issue_carries_rule_details():
    issue = RangeRule("AGE", field="age", min=15, max=99).validate(ds(age=[120]))[0]
    assert issue == Issue("R1", "AGE", "range", "age", Severity.MAJOR,
                          "Age (years) = 120 is outside the allowed range 15–99")


# ---------------------------------------------------------------- range
def test_range_inclusive_bounds_and_blanks():
    rule = RangeRule("r", field="age", min=15, max=99)
    assert flagged(rule, ds(age=[15, 99, 14, 100, np.nan, 50.5])) == ["R3", "R4"]


def test_range_one_sided():
    assert flagged(RangeRule("r", field="x", min=0), ds(x=[-1, 0, 1e9])) == ["R1"]
    assert flagged(RangeRule("r", field="x", max=10), ds(x=[-50, 11])) == ["R2"]


def test_range_flags_text_in_numeric_field():
    issues = RangeRule("r", field="age", min=0, max=99).validate(ds(age=[30, "thirty", "41"]))
    assert [i.record_id for i in issues] == ["R2"]
    assert "not a number" in issues[0].message


@pytest.mark.parametrize("kwargs", [{}, {"min": 5, "max": 1}, {"min": "low"}])
def test_range_bad_config(kwargs):
    with pytest.raises(RuleConfigError):
        RangeRule("r", field="x", **kwargs)


# ---------------------------------------------------------------- missing
def test_missing_one_issue_per_blank_field():
    rule = MissingValueRule("m", fields=["a", "b"])
    issues = rule.validate(ds(a=[1, None, None], b=["x", "y", None]))
    assert [(i.record_id, i.field) for i in issues] == [("R2", "a"), ("R3", "a"), ("R3", "b")]


def test_missing_accepts_single_field_and_rejects_empty():
    assert flagged(MissingValueRule("m", fields="a"), ds(a=[None, 0])) == ["R1"]
    with pytest.raises(RuleConfigError):
        MissingValueRule("m", fields=[])


def test_missing_zero_and_no_are_answers():
    assert flagged(MissingValueRule("m", fields=["a", "b"]), ds(a=[0], b=["No"])) == []


# ---------------------------------------------------------------- consistency
def test_consistency_simple_check():
    rule = ConsistencyRule("c", check="children < hh_size")
    assert flagged(rule, ds(children=[1, 3, 4], hh_size=[3, 3, 2])) == ["R2", "R3"]


def test_consistency_with_condition():
    rule = ConsistencyRule("c", check="age >= 18", when="status != 'Never married'")
    data = ds(age=[16, 16, 30], status=["Never married", "Married", "Married"])
    assert flagged(rule, data) == ["R2"]


def test_consistency_skips_rows_with_blanks():
    rule = ConsistencyRule("c", check="age >= 18", when="status == 'Married'")
    assert flagged(rule, ds(age=[np.nan, 10], status=["Married", None])) == []


def test_consistency_detects_columns_ignoring_quoted_text():
    rule = ConsistencyRule("c", check="age >= 18", when="status in ['Married', 'age']")
    assert rule.required_columns(None) == ["age", "status"]


def test_consistency_message_uses_description():
    rule = ConsistencyRule("c", check="a < b", description="A must be below B")
    assert rule.validate(ds(a=[5], b=[2]))[0].message == "A must be below B (a = 5, b = 2)"
    custom = ConsistencyRule("c", check="a < b", message="Fix it")
    assert custom.validate(ds(a=[5], b=[2]))[0].message == "Fix it"


def test_consistency_invalid_expression():
    with pytest.raises(RuleConfigError, match="invalid check"):
        ConsistencyRule("c", check="age >=")
    with pytest.raises(RuleConfigError, match="cannot evaluate"):
        ConsistencyRule("c", check="age.nonexistent_method() > 1").validate(ds(age=[1]))


# ---------------------------------------------------------------- skip logic
def test_skip_logic_both_directions():
    rule = SkipLogicRule("s", gate="owns", follow_up="acres", values=["Yes"])
    data = ds(owns=["Yes", "Yes", "No", "No", None],
              acres=[2.0, np.nan, np.nan, 3.0, 5.0])
    issues = rule.validate(data)
    assert sorted(i.record_id for i in issues) == ["R2", "R4"]
    messages = {i.record_id: i.message for i in issues}
    assert "blank although" in messages["R2"] and "should have been skipped" in messages["R4"]


def test_skip_logic_numeric_codes():
    rule = SkipLogicRule("s", gate="owns", follow_up="acres", values=[1])
    assert flagged(rule, ds(owns=[1.0, 2.0], acres=[np.nan, np.nan])) == ["R1"]


# ---------------------------------------------------------------- duration
def test_duration_short_long_negative():
    start = pd.to_datetime(["2026-09-01 09:00"] * 5)
    end = pd.to_datetime(["2026-09-01 09:45", "2026-09-01 09:05", "2026-09-01 13:00",
                          "2026-09-01 08:30", None])
    rule = DurationRule("d", min_minutes=15, max_minutes=180)
    issues = rule.validate(ds(start_time=start, end_time=end))
    assert [i.record_id for i in issues] == ["R2", "R3", "R4"]
    assert "5 minutes (minimum 15)" in issues[0].message
    assert "240 minutes (maximum 180)" in issues[1].message
    assert "ends 30 minutes before it starts" in issues[2].message


def test_duration_custom_columns():
    rule = DurationRule("d", min_minutes=10, start="t0", end="t1")
    data = ds(t0=pd.to_datetime(["2026-09-01 09:00"]), t1=pd.to_datetime(["2026-09-01 09:02"]))
    assert rule.required_columns(data) == ["t0", "t1"]
    assert flagged(rule, data) == ["R1"]


def test_duration_bad_limits():
    with pytest.raises(RuleConfigError):
        DurationRule("d", min_minutes=60, max_minutes=10)


# ---------------------------------------------------------------- missing columns
def test_missing_columns_reported():
    rule = SkipLogicRule("s", gate="owns", follow_up="acres", values="Yes")
    assert rule.missing_columns(ds(owns=["Yes"])) == ["acres"]
