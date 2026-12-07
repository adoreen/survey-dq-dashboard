"""Tests for the synthetic data generator.

``violations()`` below is a deliberately simple, independent reference checker. It is
not the real ValidationEngine (that arrives in Week 2). It proves that clean records
break no rule and that each planted error breaks the rule it claims to.
"""

from __future__ import annotations

import time

import numpy as np
import pandas as pd
import pytest

from dq_dashboard.synthetic import (
    SUPPORTED_FORMATS, GeneratorConfig, SurveyExporter, SyntheticSurveyGenerator,
)
from dq_dashboard.synthetic import schema
from dq_dashboard.synthetic.exporter import load_survey_frame


@pytest.fixture(scope="module")
def survey():
    return SyntheticSurveyGenerator(GeneratorConfig(n_records=5000, seed=42)).generate()


def violations(df: pd.DataFrame) -> dict[str, set[str]]:
    """Record IDs breaking each rule category (reference implementation for tests)."""
    ids = df["record_id"]
    out: dict[str, set[str]] = {}

    bad = pd.Series(False, index=df.index)
    for col, (lo, hi) in schema.VALID_RANGES.items():
        v = pd.to_numeric(df[col], errors="coerce")
        bad |= v.notna() & ((v < lo) | (v > hi))
    out["range"] = set(ids[bad])

    age = pd.to_numeric(df["resp_age"], errors="coerce")
    bad = (pd.to_numeric(df["children_under5"], errors="coerce")
           >= pd.to_numeric(df["hh_size"], errors="coerce")).fillna(False)
    bad |= ((age < schema.ADULT_AGE) & (age >= schema.VALID_RANGES["resp_age"][0])
            & df["marital_status"].notna() & (df["marital_status"] != "Never married")).fillna(False)
    out["consistency"] = set(ids[bad])

    out["missing"] = set(ids[df[schema.REQUIRED_FIELDS].isna().any(axis=1)])

    bad = pd.Series(False, index=df.index)
    for gate, opens, follow in schema.SKIP_PATTERNS:
        is_open = df[gate] == opens
        bad |= (is_open & df[follow].isna()) | (~is_open & df[follow].notna())
    out["skip_logic"] = set(ids[bad])

    minutes = (df["end_time"] - df["start_time"]).dt.total_seconds() / 60
    lo, hi = schema.DURATION_LIMITS_MIN
    out["duration"] = set(ids[(minutes < lo) | (minutes > hi)])

    delay = (df["submitted_at"] - df["end_time"]).dt.total_seconds() / 3600
    out["timeliness"] = set(ids[(delay < 0) | (delay > schema.MAX_UPLOAD_HOURS)])

    content = [c for c in df.columns if c not in ("record_id", "instance_uuid", "submitted_at")]
    out["duplicate"] = set(ids[df.duplicated(subset=content, keep="first")])

    income = np.log(pd.to_numeric(df["monthly_income_ugx"], errors="coerce").astype(float))
    z = (income - income.groupby(df["region"]).transform("median")) / schema.INCOME_SIGMA
    land = pd.to_numeric(df["land_acres"], errors="coerce")
    out["outlier"] = set(ids[(z.abs() > 4).fillna(False) | (land > 100).fillna(False)])
    return out


# ---------------------------------------------------------------- structure
def test_shape_and_design(survey):
    df = survey.data
    assert len(df) == 5000
    assert list(df.columns) == schema.COLUMNS
    assert df["record_id"].is_unique and df["instance_uuid"].is_unique
    assert df["region"].nunique() == 4
    assert df["enumerator_id"].nunique() == 20
    assert (df.groupby("region")["enumerator_id"].nunique() == 5).all()


def test_household_ids_unique_except_planted_duplicates(survey):
    assert len(set(schema.DISTRICT_CODES.values())) == len(schema.DISTRICT_CODES)
    dup_ids = set(survey.answer_key.loc[survey.answer_key["category"] == "duplicate", "record_id"])
    originals = survey.data[~survey.data["record_id"].isin(dup_ids)]
    assert originals["hh_id"].is_unique


def test_same_seed_same_data():
    a = SyntheticSurveyGenerator(GeneratorConfig(n_records=500, seed=1)).generate()
    b = SyntheticSurveyGenerator(GeneratorConfig(n_records=500, seed=1)).generate()
    c = SyntheticSurveyGenerator(GeneratorConfig(n_records=500, seed=2)).generate()
    pd.testing.assert_frame_equal(a.data, b.data)
    pd.testing.assert_frame_equal(a.answer_key, b.answer_key)
    assert not a.data.equals(c.data)


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        GeneratorConfig(n_records=10)
    with pytest.raises(ValueError):
        GeneratorConfig(category_weights={"teleportation": 1.0})


# ---------------------------------------------------------------- ground truth
def test_every_category_planted(survey):
    counts = survey.answer_key["category"].value_counts()
    for cat in schema.ERROR_CATEGORIES:
        assert counts.get(cat, 0) >= 30, f"too few {cat} errors"


def test_one_planted_error_per_record(survey):
    assert survey.answer_key["record_id"].is_unique


def test_clean_records_break_no_rule(survey):
    found = violations(survey.data)
    clean = survey.clean_record_ids
    for cat, ids in found.items():
        assert not (ids & clean), f"clean records flagged by {cat}: {sorted(ids & clean)[:5]}"


def test_planted_errors_break_their_rule_only(survey):
    found = violations(survey.data)
    for row in survey.answer_key.itertuples():
        hits = {cat for cat, ids in found.items() if row.record_id in ids}
        assert hits == {row.category}, f"{row.record_id}: planted {row.category}, found {hits}"


def test_duplicates_point_at_real_clean_originals(survey):
    dups = survey.answer_key[survey.answer_key["category"] == "duplicate"]
    assert dups["duplicate_of"].isin(survey.clean_record_ids).all()


def test_weak_enumerators_stand_out(survey):
    errors = survey.answer_key.merge(survey.data[["record_id", "enumerator_id"]], on="record_id")
    rate = (errors.groupby("enumerator_id").size()
            / survey.data.groupby("enumerator_id").size()).fillna(0)
    weak = set(survey.enumerators.loc[survey.enumerators["is_weak"], "enumerator_id"])
    assert set(rate.nlargest(3).index) == weak


def test_dropouts_stop_early_and_teammates_take_over(survey):
    roster = survey.enumerators
    stopped = roster[roster["last_day_worked"] != ""]
    assert len(stopped) == 2 and not stopped["is_weak"].any()
    assert stopped["region"].is_unique
    last = survey.data.groupby("enumerator_id")["start_time"].max()
    for r in stopped.itertuples():
        assert last[r.enumerator_id].date().isoformat() < r.last_day_worked or             last[r.enumerator_id].date().isoformat() == r.last_day_worked
    others = last.drop(stopped["enumerator_id"])
    assert (others.dt.date == others.max().date()).mean() > 0.5  # most worked to the end
    # each enumerator's district still matches the roster after the hand-over
    home = roster.set_index("enumerator_id")["district"]
    assert (survey.data["district"] == survey.data["enumerator_id"].map(home)).all()


def test_roster_has_targets(survey):
    roster = survey.enumerators
    assert {"target", "last_day_worked"} <= set(roster.columns)
    share = len(survey.data) / len(roster)
    assert roster["target"].between(share, share * 1.4).all()


def test_uploads_follow_interviews(survey):
    df = survey.data
    late = set(survey.answer_key.loc[survey.answer_key["category"] == "timeliness", "record_id"])
    delay = (df["submitted_at"] - df[["start_time", "end_time"]].max(axis=1)).dt.total_seconds() / 3600
    on_time = ~df["record_id"].isin(late)
    assert (delay[on_time] >= 0).all() and (delay[on_time] <= 48).all()
    assert (delay[~on_time] >= 24 * 5).all()


def test_generation_is_fast():
    t0 = time.perf_counter()
    SyntheticSurveyGenerator(GeneratorConfig(n_records=5000, seed=3)).generate()
    assert time.perf_counter() - t0 < 10


# ---------------------------------------------------------------- exports
@pytest.fixture(scope="module")
def exported(survey, tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    return SurveyExporter(out).export(survey)


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_export_round_trip_keeps_errors_detectable(survey, exported, fmt):
    df = load_survey_frame(exported[fmt])
    assert len(df) == len(survey.data)
    assert set(schema.COLUMNS) <= set(df.columns)
    expected = violations(survey.data)
    got = violations(df)
    for cat in expected:
        assert got[cat] == expected[cat], f"{fmt}: {cat} differs after round trip"


def test_stata_export_has_labels(exported):
    import pyreadstat

    _, meta = pyreadstat.read_dta(str(exported["dta"]), metadataonly=True)
    assert meta.column_names_to_labels["resp_age"] == "Respondent age (years)"
    labels = meta.variable_value_labels["region"]
    assert labels[1] == "Central" and len(labels) == 4


def test_ground_truth_files_written(survey, exported):
    key = pd.read_csv(exported["answer_key"])
    assert len(key) == len(survey.answer_key)
    roster = pd.read_csv(exported["enumerators"])
    assert roster["is_weak"].sum() == 3
    assert "target" in roster.columns
