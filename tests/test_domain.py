"""Tests for the domain classes: Submission, Enumerator, Region."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from dq_dashboard.data import SourceFactory
from dq_dashboard.domain import Enumerator, Region, Submission

T0 = datetime(2026, 9, 1, 9, 0)
T1 = datetime(2026, 9, 1, 9, 45)


def make_sub(record_id="S1", enum="E1", region="Central", start=T0, end=T1, **answers):
    return Submission(record_id, enum, region, "Kampala", start, end, answers)


# ---------------------------------------------------------------- Submission
def test_submission_duration():
    assert make_sub().duration_minutes == 45
    assert make_sub(end=datetime(2026, 9, 1, 8, 30)).duration_minutes == -30
    assert make_sub(end=None).duration_minutes is None


def test_submission_is_read_only():
    sub = make_sub(age=30)
    with pytest.raises(AttributeError):
        sub.record_id = "other"
    with pytest.raises(TypeError):
        sub.answers["age"] = 99


def test_submission_normalises_missing_values():
    sub = make_sub(age=np.nan, sex="Female", start=float("nan"))
    assert sub.is_missing("age") and sub.get("age", "n/a") == "n/a"
    assert not sub.is_missing("sex")
    assert sub.is_missing("never_asked")
    assert sub.start_time is None


def test_submission_requires_id():
    with pytest.raises(ValueError):
        Submission("", "E1", "Central")


def test_submission_equality_by_id():
    assert make_sub("S1") == make_sub("S1", enum="E2")
    assert len({make_sub("S1"), make_sub("S1"), make_sub("S2")}) == 2


# ---------------------------------------------------------------- Enumerator / Region
def test_enumerator_collects_own_submissions():
    e = Enumerator("E1", region="Central")
    e.add_submission(make_sub("S1"))
    e.add_submission(make_sub("S2", end=datetime(2026, 9, 1, 9, 15)))
    assert e.n_submissions == 2 and e.record_ids == ["S1", "S2"]
    assert e.median_duration_minutes == 30
    with pytest.raises(ValueError, match="belongs to E2"):
        e.add_submission(make_sub("S3", enum="E2"))


@pytest.mark.parametrize("unit", [Enumerator("E1"), Region("Central")])
def test_quality_score_validated(unit):
    assert unit.quality_score is None
    unit.quality_score = 87.5
    assert unit.quality_score == 87.5
    for bad in (-1, 100.1):
        with pytest.raises(ValueError):
            unit.quality_score = bad
    assert unit.quality_score == 87.5


def test_region_aggregates_enumerators():
    r = Region("Central")
    e1, e2 = Enumerator("E2", "Central"), Enumerator("E1", "Central")
    e1.add_submission(make_sub("S1", enum="E2"))
    r.add_enumerator(e1)
    r.add_enumerator(e2)
    assert [e.enumerator_id for e in r.enumerators] == ["E1", "E2"]
    assert r.n_submissions == 1 and r.enumerator("E2") is e1
    with pytest.raises(ValueError, match="works in Northern"):
        r.add_enumerator(Enumerator("E3", "Northern"))


# ---------------------------------------------------------------- built from a dataset
def test_hierarchy_from_dataset(survey_files, small_survey):
    regions = SourceFactory.load(survey_files["dta"]).build_hierarchy()
    assert list(regions) == ["Central", "Eastern", "Northern", "Western"]
    assert all(len(r.enumerators) == 5 for r in regions.values())
    assert sum(r.n_submissions for r in regions.values()) == len(small_survey.data)


def test_hierarchy_handles_unknown_enumerator(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("record_id,enumerator_id,region\nA,E1,Central\nB,,\n")
    regions = SourceFactory.load(path).build_hierarchy()
    assert regions["Unknown"].enumerator("Unknown").record_ids == ["B"]
