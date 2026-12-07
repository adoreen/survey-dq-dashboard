"""Dashboard pages.

``DashboardApp`` owns the navigation and one method per page. ``app.py`` loads the data,
builds a :class:`DashboardContext` for the current filters and then runs the chosen page.
Pages link to each other with :meth:`DashboardApp.go`, which can also pre-set the
filters of the page it opens (for example "critical issues only").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import pandas as pd
import streamlit as st

from ..analytics import ProgressReport, QualityReport, ReportGenerator, ValidationResult
from . import charts, tables
from .components import (RECORD_COLUMN_CONFIG, banner, esc, page_header, pill, safe_key, section,
                         selected_row, show_issues, tile)
from .filters import Filters

#: page filters a link may pre-set, consumed by the records page on its next run
PRESETS = ("rules", "sev", "search")
SEVERITY_CHOICES = ["All", "Critical", "Major", "Minor"]


def completion_column(label: str = "Completion", **kwargs):
    """Progress bar for a 0-100 completion value (see as_percent)."""
    return st.column_config.ProgressColumn(label, min_value=0, max_value=100, format="%.0f%%",
                                           **kwargs)


def as_percent(frame: pd.DataFrame, column: str = "completion") -> pd.DataFrame:
    return frame.assign(**{column: frame[column] * 100})


def pct(x: float | None) -> str:
    return "–" if x is None or pd.isna(x) else f"{x:.0%}" if x >= 0.995 or x == 0 else f"{x:.1%}"


@dataclass
class DashboardContext:
    """Everything a page needs for the current selection."""

    result: ValidationResult      # the full validation run
    quality: QualityReport        # scores for the filtered selection
    progress: ProgressReport      # field progress for the filtered selection
    filters: Filters
    mode: str = "light"
    seconds: float = 0.0
    warnings: list[str] = field(default_factory=list)

    @property
    def view(self) -> ValidationResult:
        return self.quality.result

    @property
    def issues(self) -> pd.DataFrame:
        return self.view.issues_frame

    @cached_property
    def report(self) -> ReportGenerator:
        return ReportGenerator(self.quality)


class DashboardApp:
    """Navigation plus one method per page."""

    def __init__(self) -> None:
        self.ctx: DashboardContext | None = None
        self.pages = {
            "overview": st.Page(self.overview, title="Overview", icon=":material/space_dashboard:",
                                url_path="overview", default=True),
            "progress": st.Page(self.field_progress, title="Field progress",
                                icon=":material/route:", url_path="progress"),
            "records": st.Page(self.records, title="Flagged records", icon=":material/flag:",
                               url_path="records"),
            "enumerators": st.Page(self.enumerators, title="Enumerators", icon=":material/badge:",
                                   url_path="enumerators"),
            "regions": st.Page(self.regions, title="Regions", icon=":material/map:",
                               url_path="regions"),
            "rules": st.Page(self.rules_and_data, title="Rules & data", icon=":material/tune:",
                             url_path="rules"),
        }

    def navigation(self):
        p = self.pages
        return st.navigation({
            "Monitor": [p["overview"], p["progress"]],
            "Investigate": [p["records"], p["enumerators"], p["regions"]],
            "Set up": [p["rules"]],
        })

    def go(self, page: str, **presets) -> None:
        """Open another page, optionally pre-setting its filters (see PRESETS)."""
        for key, value in presets.items():
            st.session_state[f"preset_{key}"] = value
        st.switch_page(self.pages[page])

    # ================================================================== Overview
    def overview(self) -> None:
        c = self.ctx
        issues, n = c.issues, len(c.view.dataset)
        flagged = len(c.view.flagged_record_ids)
        critical = issues.loc[issues["severity"] == "critical", "record_id"].nunique()

        page_header("Overview", "What needs follow-up: every submission is checked against "
                                "the rules, and the results are summarised here.")
        self._idle_banner()

        t = st.columns(5)
        with t[0]:
            hint = (f"{pct(c.progress.completion)} of the {c.progress.target:,} assigned"
                    if c.progress.completion is not None else "in this selection")
            if tile("sub", f"{n:,}", "Submissions", hint, mode=c.mode, link="Field progress →"):
                self.go("progress")
        with t[1]:
            if tile("flag", f"{flagged:,}", "With issues",
                    f"{pct(c.view.flag_rate)} of submissions failed at least one check",
                    tone="amber", mode=c.mode, link="View records →"):
                self.go("records", sev="All", rules=[], search="")
        with t[2]:
            if tile("crit", f"{critical:,}", "With a critical issue",
                    "by default, interviews too short to be genuine",
                    tone="red", mode=c.mode, link="View critical →"):
                self.go("records", sev="Critical", rules=[], search="")
        with t[3]:
            if tile("clean", f"{n - flagged:,}", "Clean",
                    f"passed all {len(c.result.rules_run)} checks", tone="green", mode=c.mode,
                    link="See the checks →"):
                self.go("rules")
        with t[4]:
            if tile("score", f"{c.quality.overall_score:.1f}", "Average quality score",
                    "0–100 per record; 100 means no issues", tone="blue", mode=c.mode,
                    link="Enumerators →"):
                self.go("enumerators")

        if issues.empty:
            banner("<b>No issues found</b> for this selection.", "ok")
            return

        left, right = st.columns([1.05, 1], gap="large")
        with left:
            section("Most common issues",
                    "The checks failing most often: what is systematically wrong, "
                    "before you look at any one record.")
            self._ranked_checks()
        with right:
            section("Share of submissions flagged, by day",
                    "A rising line means quality is slipping as fieldwork goes on.")
            st.plotly_chart(charts.daily_flag_rate(c.quality.records, c.mode), width="stretch",
                            theme=None)
            with st.expander("Table"):
                daily = (c.quality.records.dropna(subset=["start_time"])
                         .assign(Day=lambda d: pd.to_datetime(d["start_time"]).dt.date,
                                 flagged=lambda d: d["n_issues"] > 0)
                         .groupby("Day").agg(Submissions=("record_id", "size"),
                                             Flagged=("flagged", "sum")))
                daily["Share flagged"] = (daily["Flagged"] / daily["Submissions"]).map(pct)
                st.dataframe(daily, width="stretch")

        section("Where problems concentrate", "Issues per 100 submissions, by region and check")
        st.plotly_chart(charts.region_check_heatmap(issues, c.quality.records, c.mode),
                        width="stretch", theme=None)
        with st.expander("Table"):
            st.dataframe(charts.issues_per_100(issues, c.quality.records), width="stretch")
        if st.button("Drill into regions →", type="tertiary", key="to_regions"):
            self.go("regions")

    def _ranked_checks(self) -> None:
        c = self.ctx
        top = tables.top_checks(c.issues, c.result.rules_run, n=8)
        for row in top.itertuples():
            with st.container(key=f"checkrow_{safe_key(row.rule_id)}"):
                a, b, d, e = st.columns([0.35, 4.2, 1.3, 0.45], vertical_alignment="center", gap="small")
                a.html(f"<div class='dq-rank'>#{row.rank}</div>")
                b.html(f"<div class='dq-check'>{esc(row.check)} {pill(row.severity)}</div>"
                       f"<div class='dq-desc'>{esc(row.rule_id)} · {esc(row.description)}</div>")
                d.html(f"<div class='dq-count'>{row.issues:,} issues"
                       f"<small>{row.records:,} records</small></div>")
                if e.button("›", key=f"chk_{safe_key(row.rule_id)}", type="tertiary",
                            help=f"Show the records failing {row.rule_id}"):
                    self.go("records", rules=[row.rule_id], sev="All", search="")

    def _idle_banner(self) -> None:
        p = self.ctx.progress
        idle = p.idle
        if idle.empty:
            return
        names = ", ".join(
            f"<b>{esc(r.enumerator_id)}</b> ({esc(r.region)}, "
            + ("nothing yet" if r.submissions == 0 else f"{int(r.days_idle)} days") + ")"
            for r in idle.head(6).itertuples())
        more = f" and {len(idle) - 6} more" if len(idle) > 6 else ""
        word = "enumerator has" if len(idle) == 1 else "enumerators have"
        banner(f"⚠ <b>{len(idle)} {word} sent no interviews for {p.idle_days}+ days:</b> "
               f"{names}{more}. Check whether they are blocked, unwell or out of airtime.", "warn")

    # ================================================================== Field progress
    def field_progress(self) -> None:
        c = self.ctx
        p = c.progress
        page_header("Field progress",
                    f"Interviews collected against each enumerator's assignment, as of "
                    f"{p.as_of:%d %b %Y} (the latest interview in the data).")

        def keep_idle_days():
            st.session_state["idle_days"] = st.session_state["_idle_days_w"]

        st.session_state.setdefault("_idle_days_w", st.session_state.get("idle_days", 3))
        st.slider("Call an enumerator idle after", 1, 14, key="_idle_days_w", format="%d days",
                  on_change=keep_idle_days, width=320,
                  help="Days since their last interview. Applies on every page.")
        self._idle_banner()

        enum = p.enumerators
        active = int((enum["days_idle"] == 0).sum())
        complete = int((enum["status"] == "Complete").sum())
        t = st.columns(4)
        with t[0]:
            if p.has_targets:
                tile("collected", pct(p.completion), "Of the assigned workload collected",
                     f"{p.submissions:,} of {p.target:,} interviews", tone="blue", mode=c.mode)
            else:
                tile("collected", f"{p.submissions:,}", "Interviews collected",
                     "upload an assignments file to measure completion", tone="blue", mode=c.mode)
        with t[1]:
            tile("idle", f"{len(p.idle)}", "Idle enumerators",
                 f"no interview for {p.idle_days}+ days", tone="red" if len(p.idle) else "green",
                 mode=c.mode)
        with t[2]:
            tile("active", f"{active}", "Active on the latest day",
                 f"sent interviews on {p.as_of:%d %b}", mode=c.mode)
        with t[3]:
            tile("complete", f"{complete}" if p.has_targets else "–", "Assignment complete",
                 "enumerators at or above their target", tone="green", mode=c.mode)

        section("Enumerators — least complete first",
                "Idle and not-started enumerators come first, then the furthest behind.")
        shown = enum.assign(collected=lambda d: d["submissions"].map("{:,}".format)
                            + d["target"].map(lambda v: "" if pd.isna(v) else f" / {int(v):,}"))
        st.dataframe(
            as_percent(shown)[["enumerator_id", "region", "status", "completion", "collected",
                   "last_submission", "days_idle"]],
            hide_index=True, width="stretch",
            column_config={
                "enumerator_id": "Enumerator", "region": "Region",
                "status": st.column_config.TextColumn("Status"),
                "completion": completion_column(help="Interviews collected ÷ interviews assigned"),
                "collected": st.column_config.TextColumn("Collected / assigned"),
                "last_submission": st.column_config.DatetimeColumn("Last interview",
                                                                   format="D MMM, HH:mm"),
                "days_idle": st.column_config.NumberColumn("Days since last", format="%d"),
            })

        left, right = st.columns([1.25, 1], gap="large")
        with left:
            section("Regions", "Completion and idle enumerators per region")
            st.dataframe(
                as_percent(p.regions).drop(columns="last_submission"), hide_index=True,
                width="stretch",
                column_config={
                    "region": "Region", "enumerators": "Enumerators",
                    "submissions": st.column_config.NumberColumn("Collected", format="%d"),
                    "target": st.column_config.NumberColumn("Assigned", format="%d"),
                    "completion": completion_column(),
                    "idle": st.column_config.NumberColumn("Idle", format="%d"),
                })
        with right:
            section("Interviews per day", "A falling tail means fieldwork is slowing down.")
            st.plotly_chart(charts.daily_submissions(c.quality.records, c.mode), width="stretch",
                            theme=None)
            with st.expander("Table"):
                daily = (pd.to_datetime(c.quality.records["start_time"]).dt.date
                         .value_counts().sort_index().rename_axis("Day").rename("Interviews"))
                st.dataframe(daily, width="stretch")

    # ================================================================== Flagged records
    def records(self) -> None:
        c = self.ctx
        state = st.session_state
        for key in PRESETS:  # links from other pages
            if f"preset_{key}" in state:
                state[f"rec_{key}"] = state.pop(f"preset_{key}")
        state.setdefault("rec_sev", "All")
        state.setdefault("rec_view", "By record")

        page_header("Flagged records", "Every submission that failed at least one check. "
                                       "Select a row to see its answers and issues.")
        f1, f3 = st.columns(2, vertical_alignment="bottom")
        f2, f4, _ = st.columns([1.3, 1, 1.7], vertical_alignment="bottom")
        rule_ids = [r.rule_id for r in c.result.rules_run]
        labels = {r.rule_id: f"{r.rule_id} · {charts.label_check(r.rule_type)}"
                  for r in c.result.rules_run}
        state["rec_rules"] = [r for r in state.get("rec_rules", []) if r in rule_ids]
        rules = f1.multiselect("Check", rule_ids, key="rec_rules", format_func=labels.get,
                               placeholder="All checks")
        sev = f2.segmented_control("Severity", SEVERITY_CHOICES, key="rec_sev") or "All"
        search = f3.text_input("Search", key="rec_search",
                               placeholder="Record, household, enumerator, message…")
        view = f4.segmented_control("Show", ["By record", "By issue"], key="rec_view") or "By record"

        table = tables.filter_issues(c.report.issues_table(), rules=rules,
                                     severity=None if sev == "All" else sev.lower(), search=search)
        if table.empty:
            banner("No issues match these settings.", "ok")
            return

        if view == "By issue":
            st.caption(f"{len(table):,} issues in {table['record_id'].nunique():,} records")
            show_issues(table, height=480)
        else:
            summary = tables.record_summary(table, c.quality.records)
            st.caption(f"{len(summary):,} records · {len(table):,} issues · worst first")
            event = st.dataframe(summary, hide_index=True, width="stretch", height=430,
                                 column_config=RECORD_COLUMN_CONFIG, on_select="rerun",
                                 selection_mode="single-row", key="rec_table")
            row = selected_row(event)
            if row is not None and row < len(summary):
                self._record_detail(summary.at[row, "record_id"])

        d1, d2, _ = st.columns([1, 1, 2])
        # callables: the files are built only when someone clicks (Excel takes about a second)
        d1.download_button("Download these issues (CSV)", lambda: table.to_csv(index=False).encode("utf-8-sig"),
                           file_name="dq_issues.csv", mime="text/csv", width="stretch",
                           on_click="ignore")
        d2.download_button("Download full report (Excel)", c.report.excel,
                           file_name="dq_report.xlsx", width="stretch", on_click="ignore",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def _record_detail(self, record_id: str) -> None:
        c = self.ctx
        dataset, cols = c.result.dataset, c.result.dataset.columns
        with st.container(border=True):
            section(f"Record {record_id}")
            for issue in c.view.issues_for(record_id):
                st.html(f"<div style='margin:2px 0'>{pill(issue.severity.value)} "
                        f"<b>{esc(charts.label_check(issue.rule_type))}</b> "
                        f"<span class='dq-desc'>({esc(issue.rule_id)})</span> — {esc(issue.message)}</div>")
            frame = dataset.frame
            answers = frame[frame[cols.record_id] == record_id].T.rename(columns=lambda _: "Answer")
            answers.index = [f"{dataset.label_for(k)} ({k})" if dataset.label_for(k) != k else k
                             for k in answers.index]
            with st.expander("All answers", expanded=False):
                st.dataframe(answers.astype(str), width="stretch")

    # ================================================================== Enumerators
    def enumerators(self) -> None:
        c = self.ctx
        enum = c.quality.enumerators.merge(
            c.progress.enumerators[["enumerator_id", "completion", "status"]],
            on="enumerator_id", how="left")
        weakest = c.quality.weakest_enumerators(3)
        page_header("Enumerators", "Ranked from lowest quality score. The three weakest are "
                                   "highlighted for supervision visits or retraining.")
        if weakest and not c.issues.empty:
            info = enum.set_index("enumerator_id")
            banner("<b>Weakest enumerators:</b> " + ", ".join(
                f"<b>{esc(e)}</b> ({esc(info.loc[e, 'region'])}, {pct(info.loc[e, 'flag_rate'])} "
                f"flagged)" for e in weakest), "bad")

        st.plotly_chart(charts.enumerator_flag_rates(enum, weakest, c.mode), width="stretch",
                        theme=None)
        st.dataframe(
            as_percent(enum)[["rank", "enumerator_id", "region", "score", "submissions", "flagged", "flag_rate",
                  "issues_per_100", "median_minutes", "completion", "status"]],
            hide_index=True, width="stretch",
            column_config={
                "rank": st.column_config.NumberColumn("Rank", help="1 = lowest quality score"),
                "enumerator_id": "Enumerator", "region": "Region", "submissions": "Submissions",
                "flagged": "With issues",
                "flag_rate": st.column_config.NumberColumn("Share flagged", format="percent"),
                "issues_per_100": st.column_config.NumberColumn("Issues per 100", format="%.1f"),
                "median_minutes": st.column_config.NumberColumn("Median interview (min)",
                                                                format="%.0f"),
                "score": st.column_config.ProgressColumn("Quality score", min_value=0,
                                                         max_value=100, format="%.1f"),
                "completion": completion_column(),
                "status": "Fieldwork",
            })

        section("Feedback for one enumerator",
                "Their issues, worst first, ready to download and discuss with them.")
        who = st.selectbox("Enumerator", enum["enumerator_id"].tolist(), index=0, width=320)
        mine = c.report.issues_table(who)
        st.caption(f"{len(mine):,} issues in {mine['record_id'].nunique():,} submissions")
        show_issues(mine, drop=("enumerator_id", "region"))
        st.download_button(f"Download {who}'s issues (CSV)", lambda: c.report.issues_csv(who),
                           file_name=f"issues_{who}.csv", mime="text/csv", on_click="ignore")

    # ================================================================== Regions (drill-down)
    def regions(self) -> None:
        c = self.ctx
        page_header("Regions", "Drill down: select a region to see its enumerators, then an "
                               "enumerator to see their flagged records.")
        st.plotly_chart(charts.region_flag_rates(c.quality.regions, c.mode), width="stretch",
                        theme=None)
        regions = c.quality.regions.merge(c.progress.regions[["region", "completion", "idle"]],
                                          on="region", how="left")
        event = st.dataframe(
            as_percent(regions), hide_index=True, width="stretch", on_select="rerun",
            selection_mode="single-row", key="drill_region",
            column_config={
                "region": "Region", "enumerators": "Enumerators", "submissions": "Submissions",
                "flagged": "With issues", "issues": "Issues",
                "flag_rate": st.column_config.NumberColumn("Share flagged", format="percent"),
                "issues_per_100": st.column_config.NumberColumn("Issues per 100", format="%.1f"),
                "score": st.column_config.ProgressColumn("Quality score", min_value=0,
                                                         max_value=100, format="%.1f"),
                "completion": completion_column(),
                "idle": st.column_config.NumberColumn("Idle enumerators", format="%d"),
            })
        row = selected_row(event)
        if row is None or row >= len(regions):
            st.caption("Select a region in the table to drill down.")
            return
        region = regions.at[row, "region"]

        section(f"Enumerators in {region}", "Lowest quality score first. Select one.")
        enum = c.quality.enumerators[c.quality.enumerators["region"] == region].reset_index(drop=True)
        event = st.dataframe(
            enum[["enumerator_id", "score", "submissions", "flagged", "flag_rate", "issues_per_100"]],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            key=f"drill_enum_{safe_key(region)}",
            column_config={
                "enumerator_id": "Enumerator", "submissions": "Submissions", "flagged": "With issues",
                "flag_rate": st.column_config.NumberColumn("Share flagged", format="percent"),
                "issues_per_100": st.column_config.NumberColumn("Issues per 100", format="%.1f"),
                "score": st.column_config.ProgressColumn("Quality score", min_value=0,
                                                         max_value=100, format="%.1f"),
            })
        row = selected_row(event)
        if row is None or row >= len(enum):
            return
        who = enum.at[row, "enumerator_id"]

        section(f"Flagged records — {who}")
        summary = tables.record_summary(c.report.issues_table(who), c.quality.records)
        st.dataframe(summary, hide_index=True, width="stretch", height=320,
                     column_config={**RECORD_COLUMN_CONFIG, "enumerator_id": None, "region": None})
        if st.button(f"Open {who}'s records in Flagged records →", type="tertiary"):
            self.go("records", search=who, rules=[], sev="All")

    # ================================================================== Rules & data
    def rules_and_data(self) -> None:
        c = self.ctx
        dataset = c.result.dataset
        page_header("Rules & data", "The checks that ran, and the data they ran on.")
        section("Rules", "Defined in rules.yaml. Add a check by adding an entry there.")
        st.dataframe(c.report.rules_table(), hide_index=True, width="stretch")
        if c.result.skipped_rules:
            banner("<b>Some rules were skipped:</b><br>" + "<br>".join(
                f"<b>{esc(rid)}</b>: {esc(why)}" for rid, why in c.result.skipped_rules.items()),
                "warn")
        if not c.issues.empty:
            section("Issues by check type")
            st.plotly_chart(charts.issues_by_check(c.issues, c.mode), width="stretch", theme=None)

        section("Data", f"{dataset.source_name} · {dataset.source_format} · {len(dataset):,} rows · "
                        f"{dataset.frame.shape[1]} columns · checked in {c.seconds:.1f}s")
        for warning in c.warnings:
            banner(esc(warning), "warn")
        if dataset.variable_labels:
            with st.expander("Variable labels"):
                st.dataframe(pd.DataFrame(dataset.variable_labels.items(),
                                          columns=["Column", "Label"]),
                             hide_index=True, width="stretch")
        st.dataframe(dataset.frame.head(200), width="stretch", height=360)
