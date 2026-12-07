# Implementation Plan: Survey Data Quality Monitoring Dashboard

CSC8101 Object-Oriented Programming · Python / Streamlit · 4 weeks

This follows the approved proposal (16 Oct 2026). There is one addition: **Stata `.dta` files
are a fourth input format**, alongside CSV, Excel and JSON. Survey teams often export
from Stata, and `.dta` files carry variable and value labels that the other formats lose.

---

## 1. Architecture

```
Presentation   app.py (Streamlit)  ── pages: Upload · Overview · Enumerators · Regions · Flagged records
                     │
Analytics      ValidationEngine ─ QualityScorer ─ AnomalyDetector ─ ReportGenerator
                     │ (composition)
Rules          ValidationRule (ABC, validate())
                 ├─ RangeRule  ├─ ConsistencyRule  ├─ MissingValueRule
                 ├─ SkipLogicRule  └─ DurationRule
               RuleFactory  ← config/rules.yaml
                     │
Domain         Submission · Enumerator · Region   (private attrs + @property)
                     │
Data           DataSource (ABC, load() -> SurveyDataset)
                 ├─ CSVSource  ├─ ExcelSource  ├─ JSONSource  └─ StataSource   ← NEW
               SourceFactory.from_path(path)  (picks the class from the file extension)
```

| Layer | OOP principle demonstrated |
|---|---|
| Data | Abstraction and inheritance. `SourceFactory` is a second Factory pattern |
| Domain | Encapsulation |
| Rules | Polymorphism and the Factory pattern |
| Analytics | Composition and separation of concerns |

`ValidationEngine` only ever calls `rule.validate(dataset)`. Adding a rule means adding a subclass
and a YAML entry. Adding a format means adding a `DataSource` subclass and one line in `SourceFactory`.
`StataSource` shows this extension point in practice.

## 2. Stata (.dta) source: design notes

* **Library:** `pyreadstat.read_dta()`, with `pandas.read_stata()` as a fallback if pyreadstat is not installed.
* **Value labels:** apply them to categorical columns (for example `region` 1 → "Central") so rules in
  `rules.yaml` can use readable values. `keep_codes=True` keeps the raw codes in a `<col>_code` column.
* **Variable labels:** store them on `SurveyDataset.metadata["variable_labels"]` and show them as
  column tooltips in the flagged-record table.
* **Missing values:** Stata extended missing values (`.a`–`.z`) are read as blank, so they count
  as missing for `MissingValueRule`.
* **Dates:** convert Stata `%tc` / `%td` to pandas datetimes so `DurationRule` can use start/end times.
* **Errors:** a corrupt file or an unsupported version (older than v104) raises `InvalidFileError`.
* **Tests:** round-trip the synthetic dataset through `.dta` and assert it produces the same issues as the CSV.
  Add a labelled-variable case and an extended-missing case.
* **Generator:** `scripts/generate_data.py --format dta` writes a labelled `.dta` file with
  `pyreadstat.write_dta`.

## 3. Proposed project layout

```
survey-dq-dashboard/
├─ app.py                       Streamlit entry point
├─ config/rules.yaml            rule definitions
├─ src/dq_dashboard/
│  ├─ exceptions.py             InvalidFileError, RuleConfigError
│  ├─ data/                     DataSource, CSV/Excel/JSON/StataSource, SourceFactory, SurveyDataset
│  ├─ domain/                   Submission, Enumerator, Region
│  ├─ rules/                    ValidationRule + 5 subclasses, RuleFactory, Issue
│  ├─ analytics/                ValidationEngine, QualityScorer, AnomalyDetector, ReportGenerator
│  └─ presentation/             chart/table helpers used by app.py
├─ scripts/
│  ├─ generate_data.py          5,000 households, 4 regions, 20 enumerators, planted errors + answer key
│  └─ evaluate.py               detection rate, false-flag rate, timing
├─ data/raw/  data/synthetic/
├─ tests/                       pytest, one file per module
└─ docs/                        this plan, UML, report
```

## 4. Week-by-week plan

### Week 1: Data layer and test dataset
- [x] UML class diagram ([uml.md](uml.md))
- [x] `SurveyDataset` (DataFrame + metadata + source name) and `ColumnMap`
- [x] `DataSource` ABC; `CSVSource`, `ExcelSource`, `JSONSource`, **`StataSource`**; `SourceFactory`
- [x] `Submission`, `Enumerator`, `Region` domain classes (+ `ScoredUnit` mixin)
- [x] `generate_data.py`: clean data first, then inject errors in all 5 categories plus duplicates and outliers.
      Write `answer_key.csv` (record_id, error_type) and export to CSV, XLSX, JSON and **DTA**
      (see [data_dictionary.md](data_dictionary.md))
- [x] Tests: each loader reads the same dataset to identical shapes and dtypes, and bad files raise `InvalidFileError`

### Week 2: Validation engine
- [x] `Issue` value object (record_id, rule_id, rule_type, field, severity, message)
- [x] `ValidationRule` ABC and the 5 rule types, vectorised with pandas
- [x] `RuleFactory` + `config/rules.yaml` schema; invalid config raises `RuleConfigError`
- [x] `ValidationEngine.run(dataset) -> ValidationResult`; `DetectionEvaluator` + `scripts/evaluate.py` (first run: 100% of 343 rule-type errors found, 0 false flags, about 1 s per format; with late uploads added: 532 of 532 across 8 categories)
- [x] Unit tests per rule (pass case, fail case, edge cases)

### Week 3: Analytics and dashboard
- [x] `QualityScorer`: record score, enumerator score, region score (weighted by severity)
- [x] `AnomalyDetector`: duplicates (exact + key-based), outliers (IQR/z-score; optional Isolation Forest).
      Built as an abstract `ValidationRule` subclass, so anomalies are configured in rules.yaml too
- [x] `ReportGenerator`: CSV/Excel issue report per enumerator and region
- [x] Streamlit: upload (CSV/XLSX/JSON/**DTA**), filters (region, enumerator, date, rule type),
      KPI tiles, issues-by-type chart, enumerator league table (weakest 3 highlighted), flagged-record table, downloads

### Week 3b: Functionality and design pass (9 Nov 2026)
Ideas taken from the UBOS SPEAR community data processor (design principles only, no branding):
- [x] **Grouped navigation**: `st.navigation` with Monitor / Investigate / Set up sections; pages are
      methods of `DashboardApp` (`presentation/views.py`), `app.py` is only the router
- [x] **Theme**: `.streamlit/config.toml` (light and dark), Inter font, navy accent, muted status colours;
      chart accent `#3d62b5` / `#6d8fd6` passes the dataviz palette validator in both modes
- [x] **Clickable workflow tiles**: Submissions → With issues → Critical → Clean → Quality score; each
      opens the page that explains it, with the records filters preset
- [x] **Most common issues**: ranked by rule, with a severity pill, each linking to its records
- [x] **Field progress**: `ProgressTracker` (completion vs target, days idle, status) and the new
      `TimelinessRule` (upload delay), with `submitted_at`, targets and two early dropouts added to the
      synthetic data; idle-enumerator banner on Overview and Field progress
- [x] **Records by record**: quality badge per record (`1 critical · 2 major`), row selection shows the
      issues and answers; by-issue view kept
- [x] **Drill-down**: Regions → enumerators → flagged records
- [x] Downloads built on click (the Excel report takes about 1 s)
- [x] Evaluation re-run: 532 of 532 planted errors found in all four formats (8 categories), 0 false flags
- [x] Fixed: `Severity.parse` rejected a `Severity` value on Python 3.11+

### Week 4: Hardening and evaluation
- [ ] Exception handling surfaced as friendly Streamlit messages
- [ ] Docstrings on all public classes; `pytest --cov` report
- [ ] `evaluate.py` against the answer key:
      ≥ 90% of planted errors detected · ≤ 5% clean records flagged · all 5 categories covered ·
      5,000 records in < 10 s (for **each** input format, including DTA)
- [ ] Screenshots, final report, push to GitHub

## 5. Running locally

```powershell
.\.venv\Scripts\Activate.ps1
pytest
streamlit run app.py
```
