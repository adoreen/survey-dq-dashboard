"""Tests for anomaly detection, quality scoring and report generation."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dq_dashboard.analytics import (
    DetectionEvaluator, QualityScorer, ReportGenerator, ValidationEngine,
)
from dq_dashboard.data import SourceFactory, SurveyDataset
from dq_dashboard.exceptions import RuleConfigError
from dq_dashboard.rules import (
    AnomalyDetector, DuplicateRule, IsolationForestRule, OutlierRule, RangeRule, RuleFactory,
    ValidationRule,
)

RULES_YAML = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"


def ds(**columns) -> SurveyDataset:
    n = len(next(iter(columns.values())))
    frame = pd.DataFrame({"record_id": [f"R{i + 1}" for i in range(n)], **columns})
    return SurveyDataset(frame, source_name="t", source_format="t")


@pytest.fixture(scope="module")
def run(survey_files):
    ruleset = RuleFactory.load(RULES_YAML)
    result = ValidationEngine.from_ruleset(ruleset).run(
        SourceFactory.load(survey_files["csv"], columns=ruleset.columns))
    return result, QualityScorer().score(result)


# ---------------------------------------------------------------- anomaly hierarchy
def test_anomaly_detectors_are_rules():
    for cls in (DuplicateRule, OutlierRule, IsolationForestRule):
        assert issubclass(cls, AnomalyDetector) and issubclass(cls, ValidationRule)
    with pytest.raises(TypeError):
        AnomalyDetector("x")


# ---------------------------------------------------------------- duplicates
def test_exact_duplicates_flag_later_copies_only():
    data = ds(hh=["H1", "H2", "H1", "H1"], age=[30, 40, 30, 30], uuid=["a", "b", "c", "d"])
    issues = DuplicateRule("D", ignore=["uuid"]).validate(data)
    assert [(i.record_id, i.message) for i in issues] == [
        ("R3", "Same answers as R1"), ("R4", "Same answers as R1")]


def test_ignore_controls_what_counts_as_identical():
    data = ds(hh=["H1", "H1"], uuid=["a", "b"])
    assert DuplicateRule("D").validate(data) == []
    assert len(DuplicateRule("D", ignore="uuid").validate(data)) == 1


def test_key_duplicates_with_different_answers():
    data = ds(hh=["H1", "H1", None, None], age=[30, 31, 20, 21])
    issues = DuplicateRule("D", key="hh").validate(data)
    assert [i.record_id for i in issues] == ["R2"]
    assert "already submitted as R1" in issues[0].message


def test_blank_cells_compare_equal_for_exact_duplicates():
    data = ds(a=[1, 1], b=[np.nan, np.nan])
    assert [i.record_id for i in DuplicateRule("D").validate(data)] == ["R2"]


# ---------------------------------------------------------------- outliers
def _values(n=200, seed=0):
    return np.random.default_rng(seed).normal(100, 10, n).round(1)


@pytest.mark.parametrize("method", ["robust_z", "iqr"])
def test_outlier_flags_extremes_both_sides(method):
    v = _values()
    v[5], v[9] = 400, -200
    issues = OutlierRule("O", field="x", method=method).validate(ds(x=v))
    assert {i.record_id for i in issues} == {"R6", "R10"}
    messages = {i.record_id: i.message for i in issues}
    assert "unusually high" in messages["R6"] and "unusually low" in messages["R10"]


def test_outlier_compares_within_groups():
    v = np.concatenate([_values(100, 1), _values(100, 2) * 10])  # group B is 10x larger
    g = ["A"] * 100 + ["B"] * 100
    v[0] = 1000  # normal for B, extreme for A
    issues = OutlierRule("O", field="x", group_by="g").validate(ds(x=v, g=g))
    assert [i.record_id for i in issues] == ["R1"]
    assert "in A" in issues[0].message
    # without grouping, the same value looks ordinary
    assert "R1" not in [i.record_id for i in OutlierRule("O", field="x").validate(ds(x=v, g=g))]


def test_outlier_log_scale_and_non_positive_values():
    v = np.exp(np.random.default_rng(3).normal(np.log(500_000), 0.5, 300)).round()
    v[0], v[1] = 50_000_000, 0
    issues = OutlierRule("O", field="x", log=True, threshold=4).validate(ds(x=v))
    assert [i.record_id for i in issues] == ["R1"]


def test_small_groups_fall_back_to_overall():
    v = _values(100)
    g = ["A"] * 98 + ["tiny", "tiny"]
    v[99] = 500
    issues = OutlierRule("O", field="x", group_by="g", min_group_size=30).validate(ds(x=v, g=g))
    assert "R100" in [i.record_id for i in issues]


def test_constant_values_produce_no_outliers():
    assert OutlierRule("O", field="x").validate(ds(x=[5.0] * 50)) == []


@pytest.mark.parametrize("kwargs", [{"method": "zscore"}, {"threshold": 0}])
def test_outlier_bad_config(kwargs):
    with pytest.raises(RuleConfigError):
        OutlierRule("O", field="x", **kwargs)


def test_isolation_forest_flags_roughly_contamination():
    rng = np.random.default_rng(0)
    data = ds(a=rng.normal(0, 1, 500), b=rng.normal(0, 1, 500))
    issues = IsolationForestRule("IF", fields=["a", "b"], contamination=0.02).validate(data)
    assert 5 <= len(issues) <= 15
    with pytest.raises(RuleConfigError):
        IsolationForestRule("IF", fields=["a"])


# ---------------------------------------------------------------- full run on synthetic data
def test_all_eight_categories_detected_without_false_flags(run, small_survey):
    report = DetectionEvaluator(small_survey.answer_key).evaluate(run[0])
    assert len(report.per_category) == 8 and report.not_evaluated == []
    assert report.recall == 1.0 and report.false_flags == 0


def test_weakest_enumerators_identified():
    # No dropouts here: an enumerator who stops early has so few interviews (about 15 in a
    # 600-record survey) that one bad record can outrank a genuinely weak colleague. The
    # full 5,000-record evaluation (scripts/evaluate.py) runs with dropouts and still matches.
    from dq_dashboard.synthetic import GeneratorConfig, SyntheticSurveyGenerator

    survey = SyntheticSurveyGenerator(
        GeneratorConfig(n_records=600, seed=11, n_dropout_enumerators=0)).generate()
    data = SurveyDataset(survey.data, source_name="t", source_format="t")
    quality = QualityScorer().score(
        ValidationEngine.from_ruleset(RuleFactory.load(RULES_YAML)).run(data))
    planted = set(survey.enumerators.loc[survey.enumerators["is_weak"], "enumerator_id"])
    assert set(quality.weakest_enumerators(3)) == planted


# ---------------------------------------------------------------- scoring
def test_record_scores_follow_penalties():
    data = ds(age=[30, 200, 200], hh=[1, 1, 99])
    result = ValidationEngine([RangeRule("A", field="age", max=99, severity="critical"),
                               RangeRule("H", field="hh", max=20, severity="minor")]).run(data)
    records = QualityScorer().score(result).records.set_index("record_id")
    assert records["score"].to_dict() == {"R1": 100, "R2": 50, "R3": 40}
    assert records["n_issues"].to_dict() == {"R1": 0, "R2": 1, "R3": 2}


def test_score_never_below_zero_and_custom_penalties():
    data = ds(a=[9], b=[9], c=[9])
    rules = [RangeRule(x, field=x, max=1, severity="critical") for x in "abc"]
    result = ValidationEngine(rules).run(data)
    assert QualityScorer().score(result).records["score"].iat[0] == 0
    assert QualityScorer({"critical": 5}).score(result).records["score"].iat[0] == 85
    with pytest.raises(ValueError):
        QualityScorer({"major": -1})


def test_unit_tables(run, small_survey):
    _, quality = run
    enum, regions = quality.enumerators, quality.regions
    assert len(enum) == 20 and len(regions) == 4
    assert enum["score"].is_monotonic_increasing          # worst first
    assert enum["submissions"].sum() == len(small_survey.data)
    assert (regions["enumerators"] == 5).all()
    assert list(enum["rank"]) == list(range(1, 21))
    assert 0 < quality.overall_score < 100


def test_scores_reach_domain_objects(run):
    regions = run[1].build_hierarchy()
    assert all(0 <= r.quality_score <= 100 for r in regions.values())
    assert all(e.quality_score is not None for r in regions.values() for e in r.enumerators)


def test_missing_enumerator_column_scores_as_unknown():
    result = ValidationEngine([RangeRule("A", field="age", max=99)]).run(ds(age=[30, 200]))
    quality = QualityScorer().score(result)
    assert quality.enumerators["enumerator_id"].tolist() == ["Unknown"]


# ---------------------------------------------------------------- reports
def test_issue_report_has_context(run):
    table = ReportGenerator(run[1]).issues_table()
    assert len(table) == len(run[0].issues)
    assert table[["enumerator_id", "region"]].notna().all().all()
    one = table["enumerator_id"].iat[0]
    assert set(ReportGenerator(run[1]).issues_table(one)["enumerator_id"]) == {one}


def test_csv_and_excel_downloads(run):
    gen = ReportGenerator(run[1])
    csv = pd.read_csv(io.BytesIO(gen.issues_csv()), encoding="utf-8-sig")
    assert len(csv) == len(run[0].issues)
    book = pd.read_excel(io.BytesIO(gen.excel()), sheet_name=None, engine="calamine")
    assert list(book) == ["Summary", "Enumerators", "Regions", "Issues", "Flagged records", "Rules"]
    assert len(book["Flagged records"]) == len(run[0].flagged_record_ids)


def test_write_reports_to_disk(run, tmp_path):
    paths = ReportGenerator(run[1]).write(tmp_path)
    assert all(p.exists() and p.stat().st_size > 0 for p in paths.values())
