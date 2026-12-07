"""Tests for the presentation layer and an end-to-end run of the Streamlit app."""

from __future__ import annotations

import html
from datetime import date
from pathlib import Path

import pytest

from dq_dashboard.analytics import QualityScorer, ValidationEngine
from dq_dashboard.data import SourceFactory
from dq_dashboard.presentation import Filters, apply_filters, charts
from dq_dashboard.rules import RuleFactory

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result(survey_files):
    ruleset = RuleFactory.load(ROOT / "config" / "rules.yaml")
    return ValidationEngine.from_ruleset(ruleset).run(SourceFactory.load(survey_files["csv"]))


# ---------------------------------------------------------------- filters
def test_no_filters_matches_full_scoring(result):
    full = QualityScorer().score(result)
    sliced = apply_filters(result, Filters())
    assert len(sliced.records) == len(full.records)
    assert sliced.overall_score == pytest.approx(full.overall_score)


def test_region_filter_keeps_only_that_region(result):
    q = apply_filters(result, Filters(regions=["Northern"]))
    assert set(q.records["region"]) == {"Northern"}
    assert set(q.result.issues_frame["record_id"]) <= set(q.records["record_id"])


def test_check_and_severity_filters_select_issues(result):
    q = apply_filters(result, Filters(check_types=["duration"]))
    assert set(q.result.issues_frame["rule_type"]) == {"duration"}
    q = apply_filters(result, Filters(severities=["minor"]))
    assert set(q.result.issues_frame["severity"]) == {"minor"}


def test_date_filter(result):
    q = apply_filters(result, Filters(date_range=(date(2026, 9, 1), date(2026, 9, 3))))
    days = q.records["start_time"].dt.date
    assert len(q.records) > 0 and days.min() >= date(2026, 9, 1) and days.max() <= date(2026, 9, 3)
    assert Filters(date_range=(date(2026, 9, 1), date(2026, 9, 3))).active
    assert not Filters().active


# ---------------------------------------------------------------- charts
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_every_chart_builds(result, mode):
    q = QualityScorer().score(result)
    issues = result.issues_frame
    figures = [
        charts.issues_by_check(issues, mode),
        charts.daily_flag_rate(q.records, mode),
        charts.enumerator_flag_rates(q.enumerators, q.weakest_enumerators(3), mode),
        charts.region_flag_rates(q.regions, mode),
        charts.region_check_heatmap(issues, q.records, mode),
    ]
    for fig in figures:
        assert fig.data and fig.layout.height > 0


def test_weakest_highlighted_in_their_own_trace(result):
    q = QualityScorer().score(result)
    weakest = q.weakest_enumerators(3)
    fig = charts.enumerator_flag_rates(q.enumerators, weakest)
    highlighted = [t for t in fig.data if t.name.startswith("Weakest")][0]
    assert set(highlighted.y) == set(weakest)
    assert highlighted.marker.color == charts.THEMES["light"]["series2"]


def test_heatmap_table_is_per_100(result):
    q = QualityScorer().score(result)
    table = charts.issues_per_100(result.issues_frame, q.records)
    assert list(table.index) == sorted(q.records["region"].unique())
    assert (table.values >= 0).all()


def test_check_labels():
    assert charts.label_check("skip_logic") == "Skip-logic error"
    assert charts.label_check("my_new_rule") == "My new rule"


def test_daily_submissions_chart(result):
    q = QualityScorer().score(result)
    fig = charts.daily_submissions(q.records)
    assert sum(fig.data[0].y) == len(q.records)


# ---------------------------------------------------------------- the app itself
def _app():
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=180).run()


def _page_title(at) -> str:
    heads = [h.value for h in at.get("html") if "<h1>" in h.value]
    return html.unescape(heads[0].split("<h1>")[1].split("</h1>")[0]) if heads else ""


def test_app_overview_runs_and_filters():
    at = _app()
    assert not at.exception, at.exception
    assert _page_title(at) == "Overview"
    labels = [b.label for b in at.button]
    assert {"View records →", "View critical →", "Field progress →"} <= set(labels)
    assert labels.count("›") == 8  # ranked checks, each linking to its records
    assert any("enumerators have sent no interviews" in h.value for h in at.get("html"))

    at.multiselect(key="f_regions").select("Northern").run()
    assert not at.exception, at.exception


@pytest.mark.parametrize("link, title", [
    ("View records →", "Flagged records"), ("View critical →", "Flagged records"),
    ("Field progress →", "Field progress"), ("Enumerators →", "Enumerators"),
    ("See the checks →", "Rules & data"), ("Drill into regions →", "Regions"),
])
def test_every_page_reachable_from_overview(link, title):
    at = _app()
    [b for b in at.button if b.label == link][0].click().run()
    assert not at.exception, at.exception
    assert _page_title(at) == title


def test_links_preset_the_records_filters():
    at = _app()
    [b for b in at.button if b.label == "View critical →"][0].click().run()
    assert at.session_state["rec_sev"] == "Critical"
    at = _app()
    [b for b in at.button if b.label == "›"][0].click().run()
    assert not at.exception, at.exception
    assert len(at.multiselect(key="rec_rules").value) == 1
