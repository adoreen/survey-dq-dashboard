# Survey Data Quality Monitoring Dashboard

Early detection of field data errors · CSC8101 Object-Oriented Programming · MSDS

An object-oriented Python system that loads survey exports (CSV, Excel, JSON, Stata `.dta`),
checks every submission against configurable rules, and shows supervisors which records,
enumerators and regions need follow-up on a Streamlit dashboard.

**Checks:** range · missing value · consistency · skip logic · interview duration ·
late upload · duplicate submissions · statistical outliers. All of them are configured in
[`config/rules.yaml`](config/rules.yaml).

**Dashboard pages**

| Section | Page | What it answers |
|---|---|---|
| Monitor | Overview | What needs follow-up? Clickable headline tiles, the most common failing checks (each links to its records), trend and heatmap |
| Monitor | Field progress | Is data arriving? Completion against each enumerator's assignment, idle-enumerator alerts, interviews per day |
| Investigate | Flagged records | Which records, and why? One row per record with a quality badge (for example `1 critical · 2 major`); select a row for its issues and answers |
| Investigate | Enumerators | Who needs supervision? League table, weakest three highlighted, per-enumerator feedback download |
| Investigate | Regions | Drill down: region → enumerators → their flagged records |
| Set up | Rules & data | Which checks ran, and on what data |

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
```

Requires Python 3.10+ (developed on 3.13).

## Run

```powershell
python scripts\generate_data.py      # synthetic survey with planted errors (data\synthetic\)
streamlit run app.py                 # dashboard at http://localhost:8501
python scripts\evaluate.py           # detection rate, false flags and timing vs the answer key
pytest                               # test suite
```

The dashboard opens on the sample survey. Use **Upload a file** in the sidebar to check
your own export, and optionally upload a custom `rules.yaml` and an assignments CSV
(`enumerator_id`, `target`) to measure field progress. The visual theme (light and dark)
is in [`.streamlit/config.toml`](.streamlit/config.toml).

## Project layout

| Path | Contents |
|---|---|
| `src/dq_dashboard/data/` | `DataSource` loaders (CSV, Excel, JSON, Stata), `SourceFactory`, `SurveyDataset` |
| `src/dq_dashboard/domain/` | `Submission`, `Enumerator`, `Region` |
| `src/dq_dashboard/rules/` | `ValidationRule` and its subclasses, `AnomalyDetector`, `RuleFactory` |
| `src/dq_dashboard/analytics/` | `ValidationEngine`, `QualityScorer`, `ProgressTracker`, `ReportGenerator`, `DetectionEvaluator` |
| `src/dq_dashboard/presentation/` | `DashboardApp` pages (`views.py`), components, tables, charts, filters, theme |
| `src/dq_dashboard/synthetic/` | Synthetic data generator and error injectors |
| `app.py` | Streamlit router: loads data, shared filters, runs the chosen page |
| `docs/` | [Implementation plan](docs/implementation_plan.md), [UML](docs/uml.md), [data dictionary](docs/data_dictionary.md) |
