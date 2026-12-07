"""Survey Data Quality Monitoring Dashboard (Streamlit).

Run from the project root:   streamlit run app.py

This file is the router: it loads the data, applies the filters shared by every page,
then runs the page chosen in the sidebar. The pages live in
``src/dq_dashboard/presentation/views.py``.
"""

from __future__ import annotations

import io
import time
from pathlib import Path

import streamlit as st

from dq_dashboard.analytics import ProgressTracker, ValidationEngine, ValidationResult
from dq_dashboard.data import SourceFactory
from dq_dashboard.exceptions import DQError
from dq_dashboard.presentation import DashboardApp, DashboardContext, Filters, apply_filters, charts
from dq_dashboard.presentation.theme import css
from dq_dashboard.rules import RuleFactory

ROOT = Path(__file__).resolve().parent
DEFAULT_RULES = ROOT / "config" / "rules.yaml"
SAMPLE_FILE = ROOT / "data" / "synthetic" / "household_survey.csv"
SAMPLE_ROSTER = ROOT / "data" / "synthetic" / "enumerators.csv"
UPLOAD_TYPES = [ext.lstrip(".") for ext in SourceFactory.supported_extensions()]

st.set_page_config(page_title="Survey Data Quality", page_icon=":material/fact_check:",
                   layout="wide")


# --------------------------------------------------------------------------- analysis (cached)
@st.cache_resource(show_spinner="Checking submissions…", max_entries=8)
def analyse(file_bytes: bytes, file_name: str, rules_text: str) -> tuple[ValidationResult, float]:
    import yaml

    t0 = time.perf_counter()
    ruleset = RuleFactory.from_dict(yaml.safe_load(rules_text), source="rules.yaml")
    dataset = SourceFactory.load(io.BytesIO(file_bytes), name=file_name, columns=ruleset.columns)
    result = ValidationEngine.from_ruleset(ruleset).run(dataset)
    return result, time.perf_counter() - t0


@st.cache_data(show_spinner="Generating sample data…")
def sample_bytes() -> tuple[bytes, str, bytes | None]:
    if SAMPLE_FILE.exists():
        roster = SAMPLE_ROSTER.read_bytes() if SAMPLE_ROSTER.exists() else None
        return SAMPLE_FILE.read_bytes(), SAMPLE_FILE.name, roster
    from dq_dashboard.synthetic import GeneratorConfig, SyntheticSurveyGenerator
    survey = SyntheticSurveyGenerator(GeneratorConfig()).generate()
    return (survey.data.to_csv(index=False).encode(), "sample_household_survey.csv",
            survey.enumerators.to_csv(index=False).encode())


def theme_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001 - older Streamlit versions have no theme context
        return "light"


mode = theme_mode()
st.html(css(mode))
app = DashboardApp()
page = app.navigation()

# --------------------------------------------------------------------------- sidebar: inputs
with st.sidebar:
    st.html("<div class='dq-brand'>Survey Data Quality<small>Early detection of field data "
            "errors</small></div>")
    with st.expander("Data source", expanded=True, icon=":material/upload_file:"):
        source = st.radio("Source", ["Sample survey", "Upload a file"], key="source",
                          label_visibility="collapsed")
        roster_bytes = None
        if source == "Upload a file":
            upload = st.file_uploader("Survey export", type=UPLOAD_TYPES, key="upload",
                                      help="CSV, Excel, JSON or Stata (.dta)")
            assignments = st.file_uploader(
                "Assignments (optional)", type=["csv"], key="assignments",
                help="CSV with enumerator_id and target (interviews assigned). "
                     "Used to measure field progress.")
            if upload is None:
                st.info("Upload a CSV, Excel, JSON or Stata file to begin.")
                st.stop()
            file_bytes, file_name = upload.getvalue(), upload.name
            roster_bytes = assignments.getvalue() if assignments else None
        else:
            file_bytes, file_name, roster_bytes = sample_bytes()
        rules_upload = st.file_uploader("Custom rules.yaml (optional)", type=["yaml", "yml"],
                                        key="rules_upload")
    rules_text = (rules_upload.getvalue().decode("utf-8") if rules_upload
                  else DEFAULT_RULES.read_text(encoding="utf-8"))

try:
    result, seconds = analyse(file_bytes, file_name, rules_text)
    tracker = (ProgressTracker.from_roster(io.BytesIO(roster_bytes),
                                           idle_days=st.session_state.get("idle_days", 3))
               if roster_bytes else ProgressTracker(idle_days=st.session_state.get("idle_days", 3)))
except DQError as exc:
    st.error(f"**Could not process the file.** {exc}")
    st.stop()
except Exception as exc:  # noqa: BLE001 - YAML syntax errors and anything unexpected
    st.error(f"**Something went wrong while reading the inputs.** {exc}")
    st.stop()

dataset = result.dataset
cols = dataset.columns
frame = dataset.frame

with st.sidebar:
    st.caption(f"**{dataset.source_name}** · {dataset.source_format} · {len(dataset):,} records · "
               f"checked in {seconds:.1f}s")
    if dataset.warnings or result.skipped_rules:
        st.caption(f":orange[⚠ {len(dataset.warnings)} loading warning(s), "
                   f"{len(result.skipped_rules)} rule(s) skipped — see Rules & data]")


# --------------------------------------------------------------------------- shared filters
def options(column: str) -> list[str]:
    return sorted(frame[column].dropna().astype(str).unique()) if column in frame else []


with st.container(key="filterbar"):
    f1, f2, f3, f4, f5 = st.columns([1, 1.2, 1.2, 1.2, 1])
    regions = f1.multiselect("Region", options(cols.region), placeholder="All regions", key="f_regions")
    enum_choices = (options(cols.enumerator_id) if not regions else sorted(
        frame.loc[frame[cols.region].astype(str).isin(regions), cols.enumerator_id]
        .dropna().astype(str).unique()))
    enumerators = f2.multiselect("Enumerator", enum_choices, placeholder="All enumerators",
                                 key="f_enumerators")
    date_range = None
    if cols.start_time in frame and frame[cols.start_time].notna().any():
        lo, hi = frame[cols.start_time].min().date(), frame[cols.start_time].max().date()
        picked = f3.date_input("Interview date", (lo, hi), min_value=lo, max_value=hi, key="f_dates")
        if isinstance(picked, tuple) and len(picked) == 2 and picked != (lo, hi):
            date_range = picked
    check_types = sorted({r.rule_type for r in result.rules_run})
    checks = f4.multiselect("Check type", check_types, format_func=charts.label_check,
                            placeholder="All checks", key="f_checks")
    severities = f5.multiselect("Severity", ["critical", "major", "minor"], placeholder="All",
                                key="f_severities")

filters = Filters(regions, enumerators, date_range, checks, severities)
quality = apply_filters(result, filters)
if filters.active:
    st.caption(f"Showing **{len(quality.result.dataset):,}** of {len(dataset):,} records "
               f"for the selected filters.")
if len(quality.result.dataset) == 0:
    st.info("No records match these filters.")
    st.stop()

# Progress is measured up to the latest interview in the whole dataset, so a date filter
# does not make everyone look idle.
as_of = frame[cols.start_time].max() if cols.start_time in frame else None
progress = tracker.track(quality.records, as_of, regions=regions or None,
                         enumerators=enumerators or None)

app.ctx = DashboardContext(result, quality, progress, filters, mode, seconds,
                           list(dataset.warnings))
page.run()
