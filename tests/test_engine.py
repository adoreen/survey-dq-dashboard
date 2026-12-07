"""Tests for ValidationEngine and DetectionEvaluator on the synthetic dataset."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import pytest

from dq_dashboard.analytics import DetectionEvaluator, ValidationEngine
from dq_dashboard.data import SourceFactory, SurveyDataset
from dq_dashboard.exceptions import RuleConfigError
from dq_dashboard.rules import ConsistencyRule, RangeRule, RuleFactory, ValidationRule

RULES_YAML = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"
RULE_CATEGORIES = {"range", "consistency", "missing", "skip_logic", "duration", "timeliness"}


@pytest.fixture(scope="module")
def ruleset():
    return RuleFactory.load(RULES_YAML)


@pytest.fixture(scope="module")
def results(ruleset, survey_files):
    engine = ValidationEngine.from_ruleset(ruleset)
    return {fmt: engine.run(SourceFactory.load(survey_files[fmt], columns=ruleset.columns))
            for fmt in ("csv", "xlsx", "json", "dta")}


# ---------------------------------------------------------------- detection on synthetic data
def test_every_planted_error_detected(results, small_survey):
    report = DetectionEvaluator(small_survey.answer_key).evaluate(results["csv"])
    assert set(report.per_category["category"]) == RULE_CATEGORIES | {"duplicate", "outlier"}
    assert report.recall == 1.0
    assert report.not_evaluated == []


def test_no_clean_record_flagged(results, small_survey):
    report = DetectionEvaluator(small_survey.answer_key).evaluate(results["csv"])
    assert report.false_flags == 0
    assert report.passes_targets()


def test_detected_under_the_right_category(results, small_survey):
    key = small_survey.answer_key
    key = key.set_index("record_id")["category"]
    found = results["csv"].issues_frame.groupby("record_id")["rule_type"].agg(set)
    for record_id, category in key.items():
        assert found[record_id] == {category}, record_id


@pytest.mark.parametrize("fmt", ["xlsx", "json", "dta"])
def test_same_issues_from_every_format(results, fmt):
    cols = ["record_id", "rule_id", "field"]
    a = results["csv"].issues_frame[cols].sort_values(cols, ignore_index=True)
    b = results[fmt].issues_frame[cols].sort_values(cols, ignore_index=True)
    pd.testing.assert_frame_equal(a, b)


def test_5000_records_validated_quickly(ruleset):
    from dq_dashboard.synthetic import GeneratorConfig, SyntheticSurveyGenerator

    data = SyntheticSurveyGenerator(GeneratorConfig(n_records=5000, seed=5)).generate().data
    dataset = SurveyDataset(data, source_name="mem", source_format="memory")
    t0 = time.perf_counter()
    ValidationEngine.from_ruleset(ruleset).run(dataset)
    assert time.perf_counter() - t0 < 2


# ---------------------------------------------------------------- engine behaviour
def test_engine_relies_only_on_the_interface():
    """Any ValidationRule subclass works without changing the engine (polymorphism)."""

    class AlwaysFlagFirst(ValidationRule):
        rule_type = "demo"

        def required_columns(self, dataset):
            return []

        def validate(self, dataset):
            mask = pd.Series([True] + [False] * (len(dataset) - 1))
            return self._issues(dataset, mask, "-", ["demo issue"])

    data = SurveyDataset(pd.DataFrame({"record_id": ["A", "B"]}), source_name="t", source_format="t")
    result = ValidationEngine([AlwaysFlagFirst("D1")]).run(data)
    assert result.flagged_record_ids == {"A"}


def test_rules_with_absent_columns_are_skipped():
    data = SurveyDataset(pd.DataFrame({"record_id": ["A"], "age": [200]}),
                         source_name="t", source_format="t")
    result = ValidationEngine([RangeRule("AGE", field="age", max=99),
                               RangeRule("HH", field="hh_size", max=20)]).run(data)
    assert [r.rule_id for r in result.rules_run] == ["AGE"]
    assert "hh_size" in result.skipped_rules["HH"]
    assert len(result.issues) == 1


def test_rule_that_fails_to_evaluate_is_skipped_not_fatal():
    data = SurveyDataset(pd.DataFrame({"record_id": ["A"], "age": [1]}),
                         source_name="t", source_format="t")
    result = ValidationEngine([ConsistencyRule("BAD", check="age.nope() > 1")]).run(data)
    assert "configuration error" in result.skipped_rules["BAD"]


def test_duplicate_rule_ids_rejected():
    with pytest.raises(RuleConfigError):
        ValidationEngine([RangeRule("A", field="x", max=1), RangeRule("A", field="y", max=1)])


def test_result_summaries(results):
    result = results["csv"]
    frame = result.issues_frame
    assert list(frame.columns) == ["record_id", "rule_id", "rule_type", "field", "severity",
                                   "message"]
    assert result.counts_by("rule_type").sum() == len(result.issues)
    some_id = frame.iloc[0]["record_id"]
    assert all(i.record_id == some_id for i in result.issues_for(some_id))
    assert "issues in" in result.summary()


def test_evaluator_requires_answer_key_columns():
    with pytest.raises(ValueError):
        DetectionEvaluator(pd.DataFrame({"id": []}))
