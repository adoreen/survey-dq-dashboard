"""Tests for the dashboard's table builders (pure pandas, no Streamlit)."""

from __future__ import annotations

import pandas as pd
import pytest

from dq_dashboard.presentation import tables
from dq_dashboard.rules import RangeRule, Severity

ISSUES = pd.DataFrame({
    "record_id": ["A", "A", "A", "B", "C"],
    "rule_id": ["R1", "R2", "R2", "R1", "R3"],
    "rule_type": ["range", "duration", "duration", "range", "missing"],
    "severity": ["major", "critical", "critical", "major", "minor"],
    "message": ["age 150", "too short", "too short again", "age 3", "blank sex"],
})
RECORDS = pd.DataFrame({
    "record_id": ["A", "B", "C", "D"], "enumerator_id": ["E1", "E2", "E1", "E2"],
    "region": ["N", "S", "N", "S"], "district": ["d1", "d2", "d1", "d2"],
    "start_time": pd.to_datetime(["2026-09-01"] * 4), "score": [0.0, 75.0, 90.0, 100.0],
})


@pytest.mark.parametrize("counts, badge", [
    ((0, 0, 0), "✓ clean"), ((1, 0, 0), "1 critical"), ((2, 1, 0), "2 critical · 1 major"),
    ((0, 0, 3), "3 minor"),
])
def test_quality_badge(counts, badge):
    assert tables.quality_badge(*counts) == badge


def test_record_summary_one_row_per_flagged_record_worst_first():
    summary = tables.record_summary(ISSUES, RECORDS)
    assert list(summary["record_id"]) == ["A", "B", "C"]  # D is clean, so absent
    a = summary.iloc[0]
    assert a["badge"] == "2 critical · 1 major"
    assert a["checks"] == "Out of range, Interview duration"
    assert a["n_issues"] == 3 and a["enumerator_id"] == "E1"


def test_record_summary_empty():
    assert tables.record_summary(ISSUES.iloc[0:0], RECORDS).empty


def test_top_checks_ranked_by_records_affected():
    rules = [RangeRule("R1", field="age", max=99, description="Age 15-99"),
             RangeRule("R2", field="x", max=1, severity=Severity.CRITICAL),
             RangeRule("R3", field="y", max=1, severity="minor")]
    top = tables.top_checks(ISSUES, rules, n=2)
    assert list(top["rule_id"]) == ["R1", "R2"] and list(top["rank"]) == [1, 2]
    r1 = top.iloc[0]
    assert (r1["issues"], r1["records"], r1["description"], r1["check"]) == (
        2, 2, "Age 15-99", "Out of range")
    assert top.iloc[1]["severity"] == "critical"
    assert tables.top_checks(ISSUES.iloc[0:0], rules).empty


def test_filter_issues():
    assert set(tables.filter_issues(ISSUES, rules=["R2"])["record_id"]) == {"A"}
    assert len(tables.filter_issues(ISSUES, severity="major")) == 2
    assert list(tables.filter_issues(ISSUES, search="BLANK")["record_id"]) == ["C"]
    assert len(tables.filter_issues(ISSUES)) == len(ISSUES)
