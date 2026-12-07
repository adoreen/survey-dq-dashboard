"""Tests for field progress tracking and the timeliness rule."""

from __future__ import annotations

import io

import pandas as pd
import pytest

from dq_dashboard.analytics import ProgressStatus, ProgressTracker
from dq_dashboard.data import SurveyDataset
from dq_dashboard.exceptions import InvalidFileError, RuleConfigError
from dq_dashboard.rules import RuleFactory, Severity, TimelinessRule


def records(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    """(enumerator_id, region, start_time) rows, shaped like QualityReport.records."""
    frame = pd.DataFrame(rows, columns=["enumerator_id", "region", "start_time"])
    frame["start_time"] = pd.to_datetime(frame["start_time"])
    frame.insert(0, "record_id", [f"R{i + 1}" for i in range(len(frame))])
    return frame


SAMPLE = records([
    ("E1", "North", "2026-09-01 09:00"), ("E1", "North", "2026-09-10 10:00"),
    ("E2", "North", "2026-09-01 09:00"), ("E2", "North", "2026-09-03 11:00"),
    ("E3", "South", "2026-09-09 09:00"), ("E3", "South", "2026-09-10 15:00"),
    ("E3", "South", "2026-09-10 16:00"),
])
TARGETS = {"E1": 4, "E2": 4, "E3": 3, "E4": 5}


# ---------------------------------------------------------------- ProgressTracker
def test_completion_idle_and_status():
    report = ProgressTracker(TARGETS, idle_days=3).track(SAMPLE)
    table = report.enumerators.set_index("enumerator_id")
    assert report.as_of == pd.Timestamp("2026-09-10 16:00")
    assert table.loc["E1", "completion"] == pytest.approx(0.5)
    assert table.loc["E2", "days_idle"] == 7
    assert table.loc["E2", "status"] == ProgressStatus.IDLE.value
    assert table.loc["E3", "status"] == ProgressStatus.COMPLETE.value
    assert table.loc["E1", "status"] == ProgressStatus.IN_PROGRESS.value
    # assigned but never submitted
    assert table.loc["E4", "submissions"] == 0
    assert table.loc["E4", "status"] == ProgressStatus.NOT_STARTED.value


def test_most_urgent_first_and_idle_list():
    report = ProgressTracker(TARGETS, idle_days=3).track(SAMPLE)
    assert list(report.enumerators["enumerator_id"]) == ["E4", "E2", "E1", "E3"]
    assert set(report.idle["enumerator_id"]) == {"E2", "E4"}


def test_overall_and_regional_completion():
    report = ProgressTracker(TARGETS).track(SAMPLE)
    assert report.submissions == 7 and report.target == 16
    assert report.completion == pytest.approx(7 / 16)
    regions = report.regions.set_index("region")
    assert regions.loc["South", "completion"] == pytest.approx(1.0)
    assert regions.loc["North", "idle"] == 1


def test_without_targets_idle_still_works():
    report = ProgressTracker(idle_days=5).track(SAMPLE)
    assert not report.has_targets and report.completion is None
    assert report.enumerators["completion"].isna().all()
    assert list(report.idle["enumerator_id"]) == ["E2"]


def test_idle_threshold_and_as_of():
    late = ProgressTracker(TARGETS, idle_days=10).track(SAMPLE)
    assert "E2" not in set(late.idle["enumerator_id"])
    later = ProgressTracker(TARGETS, idle_days=3).track(SAMPLE, as_of=pd.Timestamp("2026-09-20"))
    assert later.enumerators.set_index("enumerator_id").loc["E1", "days_idle"] == 10
    with pytest.raises(ValueError):
        ProgressTracker(idle_days=0)


def test_selection_keeps_unstarted_enumerators_of_that_region():
    roster = pd.DataFrame({"enumerator_id": ["E1", "E2", "E3", "E9"], "target": [4, 4, 3, 2],
                           "region": ["North", "North", "South", "North"]})
    north = SAMPLE[SAMPLE["region"] == "North"]
    report = ProgressTracker(roster).track(north, regions=["North"])
    assert set(report.enumerators["enumerator_id"]) == {"E1", "E2", "E9"}
    report = ProgressTracker(roster).track(north, enumerators=["E1"])
    assert list(report.enumerators["enumerator_id"]) == ["E1"]


def test_roster_file(tmp_path):
    path = tmp_path / "roster.csv"
    path.write_text("enumerator_id,target,name\nE1,4,Ann\nE2,4,Bo\n")
    report = ProgressTracker.from_roster(path).track(SAMPLE)
    assert report.has_targets and report.target == 8  # E3 has no target, so is not counted


@pytest.mark.parametrize("content, message", [
    ("enumerator,goal\nE1,4\n", "need the column"),
    ("enumerator_id,target\nE1,lots\n", "whole number"),
    ("enumerator_id,target\nE1,4\nE1,5\n", "more than once"),
])
def test_bad_roster_rejected(content, message):
    with pytest.raises(InvalidFileError, match=message):
        ProgressTracker.from_roster(io.BytesIO(content.encode()))


def test_synthetic_roster_finds_the_dropouts(small_survey):
    from dq_dashboard.analytics import QualityScorer, ValidationEngine
    from dq_dashboard.data import SourceFactory  # noqa: F401 - imported for parity with app

    data = SurveyDataset(small_survey.data, source_name="t", source_format="t")
    quality = QualityScorer().score(ValidationEngine([]).run(data))
    report = ProgressTracker(small_survey.enumerators).track(quality.records)
    stopped = set(small_survey.enumerators.loc[
        small_survey.enumerators["last_day_worked"] != "", "enumerator_id"])
    assert stopped and stopped <= set(report.idle["enumerator_id"])


# ---------------------------------------------------------------- TimelinessRule
def ds(**columns) -> SurveyDataset:
    n = len(next(iter(columns.values())))
    frame = pd.DataFrame({"record_id": [f"R{i + 1}" for i in range(n)], **columns})
    return SurveyDataset(frame, source_name="t", source_format="t")


def test_timeliness_late_early_and_blank():
    end = pd.to_datetime(["2026-09-01 10:00"] * 5)
    received = pd.to_datetime(["2026-09-01 18:00", "2026-09-04 11:00", "2026-09-12 10:00",
                               "2026-09-01 07:00", None])
    issues = TimelinessRule("T", max_hours=72).validate(ds(end_time=end, submitted_at=received))
    assert [i.record_id for i in issues] == ["R2", "R3", "R4"]
    assert "73 hours after" in issues[0].message
    assert "11 days after" in issues[1].message
    assert "3 hours before" in issues[2].message
    assert all(i.severity is Severity.MINOR and i.field == "submitted_at" for i in issues)


def test_timeliness_config():
    rule = RuleFactory.create({"id": "T", "type": "timeliness", "max_hours": 24,
                               "submitted": "synced", "end": "finished"})
    assert rule.required_columns(ds(a=[1])) == ["finished", "synced"]
    assert rule.missing_columns(ds(a=[1])) == ["finished", "synced"]
    for bad in (0, -5, "soon"):
        with pytest.raises(RuleConfigError):
            TimelinessRule("T", max_hours=bad)
    with pytest.raises(RuleConfigError, match="missing required"):
        RuleFactory.create({"id": "T", "type": "timeliness"})
