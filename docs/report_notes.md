# Report notes: Survey Data Quality Monitoring Dashboard

Source material for the final CSC8101 report. Collected on 9 November 2026 from the code, tests,
evaluation runs and the approved proposal. The headings follow a usual report structure, so each
section can be turned into prose in Word. Items in **[brackets]** are for you to fill in.

---

## 0. Front matter

| Field | Value |
|---|---|
| Course | CSC8101 Object-Oriented Programming, Advent 2026 |
| Title | Survey Data Quality Monitoring Dashboard: Early Detection of Field Data Errors |
| Student / Reg. No / Programme | **[name] · [number] · MSc [programme]** |
| Lecturer / Date | **[lecturer] · [submission date]** |
| Repository | **[GitHub URL, not created yet]** |
| Live demo | https://dq.15-235-248-100.sslip.io |

### Draft abstract (about 150 words)

Household survey errors are usually found after fieldwork, when fixing them means costly re-visits.
This project built an object-oriented Python system that checks survey submissions against
configurable rules soon after collection and shows supervisors which records, enumerators and
regions need follow-up. The system reads CSV, Excel, JSON and Stata exports into one dataset. It
applies 19 checks of 9 types, defined in a YAML file (range, missing value, consistency, skip logic,
interview duration, upload timeliness, duplicates, statistical outliers and an optional Isolation
Forest). It scores quality at record, enumerator and region level, and presents the results on a
six-page Streamlit dashboard. On a synthetic survey of 5,000 households with 532 deliberately
planted errors, the system found every error (100% recall) in all four formats, flagged no clean
records, and processed each file in under 1.5 seconds. It also identified the three planted weak
enumerators.

---

## 1. Introduction and background

- Taken from the proposal: national statistical offices rely on surveys, and quality is judged on
  accuracy, completeness, consistency and **timeliness** [1], [2].
- With electronic data collection, data arrives every day, but checks often run in batch after
  fieldwork. Errors found late mean re-visits or dropped records, which shrink the sample and can
  bias estimates [3].
- **Gap:** supervisors have no single, extensible tool that applies configurable checks to
  incoming data and shows them where to act.

## 2. Objectives and how far they were met

| # | Proposal objective | Delivered | Evidence |
|---|---|---|---|
| Main | OOP system that detects quality issues close to collection, with a dashboard | Met | Working app, live demo |
| 1 | Loaders for CSV, Excel, JSON in one structure | **Exceeded**: Stata `.dta` added as a 4th format | `data/sources.py`, `test_sources.py` |
| 2 | Configurable engine with 5 rule types in YAML | **Exceeded**: 6 rule types plus 3 anomaly types; 19 rules enabled | `rules/types.py`, `config/rules.yaml` |
| 3 | Record, enumerator and region scores; duplicates and outliers | Met | `analytics/scoring.py`, `rules/anomaly.py` |
| 4 | Dashboard with filters, charts, flagged-record table, downloads | **Exceeded**: 6 pages, drill-down, field progress | `presentation/views.py` |
| 5 | Evaluate on synthetic data with planted errors | Met: all targets passed | `scripts/evaluate.py` (section 7) |

### Changes from the proposal (explain these in the report)

1. **Stata `.dta` input.** Survey teams often export from Stata, and `.dta` files keep variable
   and value labels.
2. **Timeliness check (`TimelinessRule`).** The proposal cites timeliness as a quality dimension
   but had no check for it. Records uploaded more than 72 hours after the interview are now
   flagged.
3. **Field progress (`ProgressTracker`).** Shows completion against each enumerator's target and
   finds enumerators who have stopped submitting.
4. **Anomaly detection as rules.** `AnomalyDetector` is a subclass of `ValidationRule`, so
   duplicates and outliers are configured in the same YAML file and run by the same engine.
5. **Dashboard redesign** with grouped navigation and drill-down. This followed a review of an
   existing national statistics data-processing portal. Only its design principles were used, no
   branding.

## 3. System design

### 3.1 Layered architecture (one figure)

```
Presentation  app.py (router) → DashboardApp pages, components, charts, filters, theme
Analytics     ValidationEngine · QualityScorer · ProgressTracker · ReportGenerator · DetectionEvaluator
Rules         ValidationRule (ABC) → 6 rule types; AnomalyDetector (ABC) → 3 types; RuleFactory ← rules.yaml
Domain        Submission · Enumerator · Region (ScoredUnit mixin)
Data          DataSource (ABC) → CSV / Excel / JSON / Stata sources; SourceFactory; SurveyDataset; ColumnMap
```

Each layer depends only on the layer below it. `app.py` loads the data, applies the shared
filters and runs the chosen page. It contains no validation logic.

### 3.2 OOP principles, with concrete examples (core of the marking)

| Principle | Where it is used | Talking point |
|---|---|---|
| Abstraction | `DataSource._read()`, `ValidationRule.validate()`, `ErrorInjector.inject()` are abstract | Callers depend on the interface, not the implementation |
| Inheritance | 4 loaders; 6 rule types; 3 levels `ValidationRule` → `AnomalyDetector` → `OutlierRule`; 6 error injectors; `ScoredUnit` mixin | Shared behaviour sits in the base class (for example `_issues()` builds Issue objects) |
| Polymorphism | `ValidationEngine` calls `rule.validate(dataset)` on any rule; `SourceFactory.load()` works for any format | Adding `TimelinessRule` needed **no change to the engine**: this is the strongest example to give |
| Encapsulation | Name-mangled private attributes and read-only properties in `Submission`, `Enumerator`, `Region`; `quality_score` setter validates 0–100; frozen `Issue` dataclass | Invalid state cannot be created |
| Composition | `Region` → `Enumerator` → `Submission`; engine holds rules; `ReportGenerator` holds a `QualityReport`; `DashboardApp` holds a `DashboardContext` | |
| Factory pattern | `SourceFactory` (by file extension), `RuleFactory` (by `type:` in YAML), both extensible with `register()` | Open/closed principle |
| Template Method | `DataSource.load()` fixes the steps (read → standardise → wrap); subclasses supply `_read()` | |
| Custom exceptions | `DQError` → `InvalidFileError`, `RuleConfigError`; shown to the user as a clear message in `app.py` | |
| Enumerations / value objects | `Severity` (weights), `ProgressStatus`; `Issue`, `ColumnMap`, `RuleSet` | |

**Figures:** the UML class diagrams in `docs/uml.md` (Mermaid; export them to PNG at
mermaid.live). **To do:** add `TimelinessRule`, `ProgressTracker`/`ProgressReport` and
`DashboardApp` to the diagrams, because they are not there yet.

### 3.3 Extension example (worth a short subsection)

Steps taken to add the timeliness check, to show the design works:
1. Write a `TimelinessRule(ValidationRule)` subclass (about 50 lines).
2. Register it with `RuleFactory`.
3. Add 5 lines to `rules.yaml`.

There were no changes to the engine, the scoring or the dashboard code, yet the new check appeared
on every page and in every report.

## 4. Implementation

**Technology:** Python 3.13 (deployed on 3.14), pandas, NumPy, Streamlit 1.66, Plotly,
PyYAML, pyreadstat, openpyxl/calamine, Faker, scikit-learn (optional), pytest and pytest-cov.

**Size:** about 3,900 lines in `src/` and `app.py`, and about 1,560 lines of tests.

### 4.1 Data layer
- `SourceFactory.from_path()` picks the loader from the file extension.
- All four loaders produce the same `SurveyDataset`: a DataFrame plus variable labels, value
  labels, warnings and the source name.
- **Stata:** value labels are applied (1 → "Central"), variable labels are kept for tooltips,
  extended missing values `.a`–`.z` become blank, and `%tc`/`%td` dates are converted.
- `ColumnMap` lets surveys with different column names be mapped in YAML.

### 4.2 Rules (from `config/rules.yaml`)

| Type | Rules | Example |
|---|---|---|
| range | 8 | Age 15–99, household size 1–20, GPS inside Uganda |
| missing | 2 | Core respondent questions; housing section |
| consistency | 2 | Children under 5 < household size; ever-married ⇒ age ≥ 18 |
| skip_logic | 2 | `land_acres` only if `owns_land = Yes`; same for livestock |
| duration | 1 | Interview 15–180 minutes |
| timeliness | 1 | Uploaded within 72 h of the interview |
| duplicate | 1 | Same content re-sent, or same household ID |
| outlier | 2 | Robust z-score > 4 on log income (by region) and on land size |
| isolation_forest | 1 (off) | Optional multivariate check, about 1% flagged by design |

- Every flag is an `Issue` (record, rule, field, severity, plain-English message). This deals
  with the proposal risk that "outlier detection gives unexplained alarms".
- Severities are critical, major and minor. They are weighted in the quality score.

### 4.3 Analytics
- `ValidationEngine.run()` returns a `ValidationResult`. Rules whose columns are missing are
  skipped and reported, not crashed on.
- `QualityScorer` turns issues into penalties weighted by severity, giving a 0–100 score for each
  record, enumerator and region, and the weakest enumerators.
- `ProgressTracker` gives completion against target, days idle, and a status (not started, idle,
  in progress, complete) for each enumerator and region. Targets come from an optional
  assignments CSV.
- `ReportGenerator` writes CSV and Excel issue reports, including feedback for each enumerator.

### 4.4 Synthetic data generator
- 5,000 households, 4 regions, 20 districts and 20 enumerators, fieldwork 1–21 September 2026,
  seed 42. The same seed always gives the same files.
- The data is generated clean first. Then **532 errors (10.6%) in 8 categories** are planted,
  one per corrupted record, and an `answer_key.csv` records them.
- Three weak enumerators (ENUM02, ENUM14, ENUM15) have a 22–30% error rate; the others have 3–7%.
- Two enumerators (ENUM12, ENUM18) stop early, so the field-progress alerts have something to show.
- The data is exported to CSV, XLSX, JSON and DTA.
- Tests check that no clean record fails any check, and that each planted error fails only its
  own category.

### 4.5 Dashboard (six pages, three sections)

| Section | Page | Supervisor question |
|---|---|---|
| Monitor | Overview | What needs follow-up? Clickable tiles (Submissions → With issues → Critical → Clean → Quality score), most common failing checks, trend, heatmap |
| Monitor | Field progress | Is data arriving? Completion against target, idle-enumerator alert, interviews per day |
| Investigate | Flagged records | Which records, and why? One row per record with a badge (for example "1 critical · 2 major"); select a row for its issues and answers |
| Investigate | Enumerators | Who needs supervision? League table with the weakest 3 highlighted; per-enumerator feedback download |
| Investigate | Regions | Drill-down: region → enumerators → their records |
| Set up | Rules & data | Which checks ran, on what data |

- Shared filters: region, enumerator, date, check, severity.
- Upload your own file, rules and assignments in the sidebar.
- Light and dark themes. Chart colours were checked for colour-blind safety and contrast.
- Downloads are built only when clicked, because the Excel report takes about 1 s.

## 5. Testing

- **196 automated tests pass. Statement coverage is 95%** (2,158 statements, 106 missed).
  The lowest modules are `views.py` at 85% and `evaluation.py` at 82%.
- Test files cover the environment, sources, domain, rules, rule factory, engine, analytics,
  progress, tables, the synthetic generator and the dashboard.
- Kinds of test:
  - unit tests for each rule (pass case, fail case, edge cases);
  - a round trip of every format, checking that each gives the same issues;
  - bad files and bad YAML must raise the custom exceptions;
  - an oracle check of the generator against the answer key;
  - **dashboard tests with Streamlit AppTest** that click through every page and check for zero
    exceptions. These were also run on the server under Python 3.14.
- Bug found by the tests: `Severity.parse()` rejected a value that was already a `Severity` on
  Python 3.11 and later. Fixed.

## 6. Deployment

- Hosted on an Ubuntu VPS.
  - Streamlit runs as a dedicated, unprivileged system user under systemd, with a 1.5 GB memory
    limit and a read-only system.
  - nginx sits in front as a reverse proxy with websocket support and a 25 MB upload limit.
  - HTTPS uses a Let's Encrypt certificate (renews automatically).
- The dashboard is public and has no login, which is acceptable because it uses synthetic data
  only. Login was out of scope in the proposal.

## 7. Evaluation results (proposal targets)

Output of `python scripts/evaluate.py` on 9 Nov 2026 (5,000 records, seed 42):

| Target (proposal) | Result | Pass |
|---|---|---|
| ≥ 90% of planted errors detected | **100%** (532 / 532) in every format | ✅ |
| ≤ 5% of clean records flagged | **0%** (0 / 4,468) | ✅ |
| All 5 error categories detected | **All 8** categories at 100% | ✅ |
| 5,000 records in < 10 s | 0.6 s CSV · 1.2 s XLSX · 1.0 s JSON · 1.4 s DTA (load + validate) | ✅ |
| Supervisor can find the 3 weakest enumerators | Ranking gives ENUM14, ENUM02, ENUM15 = the planted three | ✅ |

Recall by category (the same in all four formats):

| Category | Planted | Found |
|---|---:|---:|
| range | 82 | 82 |
| missing | 81 | 81 |
| duplicate | 75 | 75 |
| duration | 63 | 63 |
| consistency | 60 | 60 |
| skip_logic | 60 | 60 |
| timeliness | 60 | 60 |
| outlier | 51 | 51 |
| **Total** | **532** | **532** |

Validation alone takes 0.14–0.26 s; most of the time is spent loading the file. Timings vary a
little between runs.

**Be honest about this in the discussion:** 100% / 0% is expected, because the errors were planted
to match the rules, and the generator's thresholds sit clearly outside the rule limits. It shows the
rules are **implemented correctly**. It does not show how they would perform on real field data,
where errors are subtler and overlap. Outlier detection on real data would produce some false
positives.

## 8. Challenges and lessons learned

- **Planted errors interacting.** Adding upload times meant re-sent duplicates also differed in
  `submitted_at`. Fix: the duplicate rule ignores `instance_uuid` and `submitted_at`. Lesson:
  test oracles must be updated whenever the schema changes.
- **Keeping old results stable.** The new features (upload times, dropouts) use a second
  random-number stream, so existing answers, and the errors planted in them, did not change.
- **Small-sample scoring.** An enumerator with very few interviews can rank as "weak" on a single
  error. The test now uses its own survey. A possible improvement is to shrink scores for small
  samples, or to require a minimum number of interviews before ranking (future work).
- **Dashboard performance.** Streamlit reruns the whole script on every click. Analysis results are
  cached, and expensive downloads are built only when clicked.
- **Python version change.** Python 3.11 changed how enum values are handled, which exposed the
  `Severity.parse` bug.
- **Deployment.** HTTPS and nginx default-site issues when two apps share one server.

## 9. Limitations

- Evaluated on synthetic data only, so there are no real-world accuracy figures.
- Batch upload only. There is no live link to ODK, Kobo or SurveyCTO (out of scope).
- No user accounts or roles, and no way to record that a flag has been reviewed or resolved.
- The rules use a simple expression language (pandas `eval`) in YAML. Complex cross-record logic
  needs code.
- The Isolation Forest is off by default, because it flags a fixed share of records by design.

## 10. Future work

- An API connector to data-collection servers for automatic daily pulls.
- Review workflow: mark flags as confirmed, query sent or resolved.
- Login and roles, so each supervisor sees their own region.
- Scores that adjust for small samples, and alerts for each enumerator by email or SMS.
- Testing on a real (anonymised) survey round.

## 11. Conclusion (points to make)

All five specific objectives were met and all evaluation targets passed. The layered OOP design,
with abstract rules, factories and polymorphic validation, made it possible to add a new format,
a new check and a new analytics module without changing the existing core.

## References (from the proposal; add any new ones)

[1] United Nations, *United Nations National Quality Assurance Frameworks Manual for Official Statistics*. New York, NY, USA: United Nations, 2019.
[2] P. P. Biemer and L. E. Lyberg, *Introduction to Survey Quality*. Hoboken, NJ, USA: Wiley, 2003.
[3] R. M. Groves et al., *Survey Methodology*, 2nd ed. Hoboken, NJ, USA: Wiley, 2009.
**[Consider adding: Streamlit and pandas documentation; Gamma et al., *Design Patterns* (1994) for Factory and Template Method; Iglewicz and Hoaglin (1993) for the robust z-score; Liu et al. (2008) for Isolation Forest.]**

---

## Appendix A: Figures to capture for the report

1. Architecture diagram (section 3.1)
2. UML class diagrams: rules, data and analytics (from `docs/uml.md`, after the update)
3. Overview page: tiles and most common issues
4. Field progress page with the idle alert
5. Flagged records page with a selected record
6. Enumerator league table with the weakest 3 highlighted
7. Regions drill-down
8. Terminal output of `scripts/evaluate.py`
9. `pytest --cov` summary
10. Short extract of `rules.yaml` (shows that the checks are configured, not coded)

## Appendix B: Still to do before submission

- [ ] **Commit** the 9 November redesign. It is not committed yet: 23 modified files and 9 new.
- [ ] Create the GitHub repository and push. Put the link on the cover page.
- [ ] Fill in the cover-page placeholders (name, registration number, lecturer, date).
- [ ] Update the UML diagrams with the new classes (section 3.2).
- [ ] Docstrings: every class has one except `EvaluationReport`. About 130 public methods and
      properties have none, mostly one-line properties. The proposal promised docstrings on all
      public classes, which is met once `EvaluationReport` has one.
- [ ] Optional: raise coverage of `views.py` (85%) and `evaluation.py` (82%).
- [ ] Tick the Week 4 boxes in `docs/implementation_plan.md`.
- [ ] Take the screenshots in Appendix A.
