# Survey Data Quality Monitoring Dashboard: Early Detection of Field Data Errors

| | |
|---|---|
| **Course** | CSC8101 Object-Oriented Programming, Advent 2026 |
| **Student** | **[Name]** · Registration No. **[number]** · MSc **[programme]** |
| **Lecturer** | **[Lecturer]** |
| **Submission date** | **[date]** |
| **Repository** | **[GitHub URL]** |
| **Live demonstration** | https://dq.15-235-248-100.sslip.io |

---

## Abstract

Household surveys are the main source of many official statistics, yet the errors in them are
usually discovered only after fieldwork has ended, when correcting them means costly re-visits or
dropping records from the sample. This project designed and built an object-oriented Python system
that checks survey submissions against configurable rules soon after they are collected, and shows
field supervisors which records, enumerators and regions need follow-up.

The system reads survey exports in four formats (CSV, Excel, JSON and Stata) into one common
dataset structure. It applies checks that are defined in a YAML configuration file rather than in
code: 20 rules of 9 types, of which 19 are enabled by default: range, missing value, consistency, skip logic, interview duration, upload
timeliness, duplicate detection, robust statistical outliers and an optional Isolation Forest. Every
problem found becomes an explained issue with a severity. Issues are converted into quality scores
from 0 to 100 at record, enumerator and region level, field progress is tracked against each
enumerator's workload, and the results are presented on a six-page Streamlit dashboard with
filters, drill-down and downloadable reports.

The design is built in five layers around abstract base classes, two factories and polymorphic
validation, so that new file formats, new kinds of check and new analyses can be added without
changing the existing core. This was demonstrated during the project, when a Stata loader, a
timeliness check and a progress tracker were all added after the core was complete. On a synthetic
survey of 5,000 households containing 532 deliberately planted errors, the system found every error
(100% recall) in all four formats, flagged none of the 4,468 clean records, processed each file in
under one second, and correctly identified the three enumerators planted as weak. The system is
covered by 196 automated tests with 95% statement coverage and is deployed publicly over HTTPS.

---

## Contents

1. Introduction
2. Background and related work
3. Requirements
4. System design
5. Implementation
6. Testing
7. Evaluation
8. Deployment
9. Challenges and lessons learned
10. Limitations and future work
11. Conclusion
References · Appendices

---

## 1. Introduction

### 1.1 Background

National statistical offices, ministries and research organisations rely on household surveys to
measure population characteristics, living conditions, income and access to services. The value of
these surveys depends on the quality of the data collected. The United Nations quality assurance
framework for official statistics describes quality in terms of several dimensions, of which
accuracy, completeness, coherence (consistency) and timeliness are the most directly affected by
what happens in the field [1]. Biemer and Lyberg describe the total survey error framework, in which
errors introduced during data collection, such as interviewer mistakes, skipped questions and
fabricated interviews, are a major and avoidable component of the total error [2].

Over the last decade most large surveys have moved from paper questionnaires to electronic data
collection on tablets and phones, using tools such as CSPro, ODK, KoboToolbox, SurveyCTO and Survey
Solutions. Electronic collection means that data reaches a central server every day while
fieldwork is still running. In principle this allows problems to be found and corrected while the
interviewer is still in the area. In practice, many survey teams still run their consistency and
plausibility checks in batch, after fieldwork, using scripts written for that particular survey.
When an error is found weeks later, the options are expensive: send the team back, call the
household, impute the value, or drop the record. Each dropped record reduces the effective sample
size and, if errors are concentrated in particular areas or interviewers, can bias the estimates
[3].

### 1.2 Problem statement

Field supervisors need to know, every day, three things: which submissions contain errors, which
interviewers are producing those errors, and whether data is arriving from every team at all. The
information to answer these questions is in the submitted data, but supervisors usually lack a
single tool that:

- applies a consistent, configurable set of checks to incoming data from any common export format;
- explains each problem in plain language, so that it can be acted on;
- summarises quality by enumerator and region, so that supervision effort goes where it is needed;
- shows field progress and silent teams alongside quality; and
- can be extended to a new survey or a new kind of check without rewriting it.

### 1.3 Aim and objectives

The main aim was to design and implement an object-oriented system that detects data quality issues
in household survey submissions close to the time of collection, and presents them on an
interactive dashboard for supervisors. The specific objectives, as approved in the project proposal,
were to:

1. build data loaders for CSV, Excel and JSON exports that produce one common data structure;
2. build a configurable validation engine with at least five rule types defined in YAML;
3. compute quality scores at record, enumerator and region level, and detect duplicates and outliers;
4. build a dashboard with filters, charts, a flagged-record table and downloadable reports; and
5. evaluate the system on synthetic data containing planted errors against measurable targets.

### 1.4 Scope

The system works on exported survey files uploaded in batches. Live connections to data collection
servers, user accounts and roles, and a workflow for resolving flagged issues were outside the scope
of the proposal and are discussed as future work. The system was evaluated on synthetic data only,
because real survey microdata is confidential.

### 1.5 Structure of this report

Chapter 2 reviews the background on survey quality and the techniques used. Chapter 3 sets out the
requirements. Chapter 4 describes the architecture and the object-oriented design, which is the core
of the project. Chapter 5 explains how each part was implemented. Chapters 6 and 7 cover testing and
evaluation against the proposal targets. Chapter 8 describes deployment. Chapters 9 to 11 discuss
challenges, limitations, future work and conclusions.

---

## 2. Background and related work

### 2.1 Dimensions of survey data quality

The checks in this system map onto recognised quality dimensions:

| Quality dimension [1], [2] | Typical field problem | Check type in this system |
|---|---|---|
| Accuracy | Impossible or implausible values (age 140, GPS outside the country) | Range, outlier |
| Completeness | Required questions left blank | Missing value |
| Consistency (coherence) | Answers that contradict each other (a 12-year-old who is married) | Consistency, skip logic |
| Validity of process | Interviews completed too quickly to be genuine | Duration |
| Timeliness | Data uploaded days after the interview | Timeliness |
| Uniqueness | The same household submitted twice | Duplicate |

### 2.2 Deterministic edits

Most survey checks are deterministic edit rules: a condition that a valid record must satisfy. They
fall into a small number of families: a value must lie in a range, a required field must be present,
two fields must be consistent with each other, and a follow-up question must be answered only when
its gate question allows it (skip logic). Because these families are few and well defined, they lend
themselves to a design in which each family is a class and each concrete check is a configured
instance of that class.

### 2.3 Statistical outlier detection

Some errors cannot be caught by a fixed limit, because what is plausible depends on context. A
monthly income that is normal in the capital may be extreme in a rural region. Statistical outlier
detection compares each value with the distribution of similar values.

- **Classical z-score.** The distance from the mean in standard deviations. It is sensitive to the
  very outliers it is trying to find, because extreme values inflate both the mean and the standard
  deviation.
- **Robust z-score.** Iglewicz and Hoaglin recommend replacing the mean with the median and the
  standard deviation with the median absolute deviation (MAD), scaled by 1.4826 so that it matches
  the standard deviation for normal data [4]. A few extreme values barely move these statistics.
- **Tukey fences (IQR).** Values more than a multiple of the interquartile range beyond the first or
  third quartile are flagged.
- **Isolation Forest.** A multivariate method that isolates unusual combinations of values by random
  partitioning: anomalies need fewer splits to isolate [5]. It finds records that are unusual as a
  whole, even when each value is plausible on its own, but it flags a fixed proportion of records by
  design.

Skewed amounts such as income are usually compared on a log scale before applying these methods.

### 2.4 Object-oriented design patterns

The design uses well-known patterns from Gamma et al. [6]: **Factory** (to create the right loader or
rule from a file extension or a configuration entry), **Template Method** (to fix the steps of loading
a file while letting each format supply one step), and composition over inheritance for the analytics
layer. The open/closed principle, that software should be open for extension but closed for
modification, is the main quality the design aims for.

### 2.5 Existing tools

Data collection platforms have built-in constraints on single questions, and some, such as Survey
Solutions and CSPro, support cross-question checks inside the questionnaire. These checks stop an
interviewer entering an impossible value, but they do not compare an interviewer with their peers,
detect duplicates across devices, track progress or summarise quality for a supervisor. A review of
an existing national statistics data-processing portal informed the dashboard layout (grouped
navigation, workflow tiles and drill-down); only its design principles were used.

---

## 3. Requirements

### 3.1 Functional requirements

| ID | Requirement | Met by |
|---|---|---|
| FR1 | Load CSV, Excel, JSON and Stata survey exports into one structure | `DataSource` subclasses, `SourceFactory`, `SurveyDataset` |
| FR2 | Allow surveys with different column names | `ColumnMap` in `rules.yaml` |
| FR3 | Define checks in a configuration file without writing code | `RuleFactory`, `config/rules.yaml` |
| FR4 | Report each problem with the record, field, severity and a plain-English message | `Issue` value object |
| FR5 | Detect exact and key-based duplicate submissions | `DuplicateRule` |
| FR6 | Detect outliers within groups such as regions | `OutlierRule` |
| FR7 | Score quality for records, enumerators and regions and rank enumerators | `QualityScorer`, `QualityReport` |
| FR8 | Track progress against targets and flag idle enumerators | `ProgressTracker` |
| FR9 | Provide a dashboard with filters, charts, drill-down and a record table | `DashboardApp` |
| FR10 | Export issue reports, including per-enumerator feedback | `ReportGenerator` |
| FR11 | Let users upload their own data, rules and assignments | Dashboard sidebar |

### 3.2 Non-functional requirements

| ID | Requirement | Target | Result |
|---|---|---|---|
| NFR1 | Performance | 5,000 records in under 10 s | 0.4–0.9 s per format |
| NFR2 | Extensibility | New format or check without engine changes | Demonstrated (Section 4.6) |
| NFR3 | Robustness | Bad files and bad configuration give clear messages, not crashes | Custom exceptions surfaced in the UI |
| NFR4 | Explainability | Every flag carries a reason | Every `Issue` has a message |
| NFR5 | Maintainability | Automated tests, docstrings on public classes | 196 tests, 95% coverage |
| NFR6 | Accessibility | Readable charts in light and dark mode, colour-blind safe | Palette checked for contrast |

---

## 4. System design

### 4.1 Layered architecture

The system is organised in five layers. Each layer depends only on the layer below it, which keeps
responsibilities separate and lets each layer be tested on its own.

**[Figure 1: Layered architecture diagram]**

```
Presentation  app.py (router) → DashboardApp pages, components, charts, filters, theme
Analytics     ValidationEngine · QualityScorer · ProgressTracker · ReportGenerator · DetectionEvaluator
Rules         ValidationRule (ABC) → 6 rule types; AnomalyDetector (ABC) → 3 types; RuleFactory ← rules.yaml
Domain        Submission · Enumerator · Region (ScoredUnit mixin)
Data          DataSource (ABC) → CSV / Excel / JSON / Stata sources; SourceFactory; SurveyDataset; ColumnMap
```

- The **data layer** turns a file of any supported format into a `SurveyDataset`.
- The **domain layer** models the real-world entities: submissions, enumerators and regions.
- The **rules layer** defines what a check is and how checks are created from configuration.
- The **analytics layer** runs the checks and turns the results into scores, progress figures and reports.
- The **presentation layer** shows the results. `app.py` only loads data, applies shared filters and
  routes to a page; it contains no validation logic.

### 4.2 Processing flow

A typical run follows these steps:

1. `SourceFactory.from_path()` chooses the loader from the file extension, and its `load()` method
   returns a `SurveyDataset`.
2. `RuleFactory.load("rules.yaml")` reads the configuration and returns a `RuleSet` of rule objects
   and a `ColumnMap`.
3. `ValidationEngine.run(dataset)` calls `validate()` on every rule and collects the issues in a
   `ValidationResult`. Rules whose columns are missing are skipped and listed, not fatal.
4. `QualityScorer.score(result)` produces a `QualityReport` with record, enumerator and region tables.
5. `ProgressTracker.track(records)` produces a `ProgressReport`.
6. `DashboardApp` renders the pages from these objects, and `ReportGenerator` writes CSV and Excel
   files on request.

**[Figure 2: Sequence diagram of one validation run]**

### 4.3 Class design by layer

**[Figures 3–5: UML class diagrams for the data, rules and analytics layers, from `docs/uml.md`]**

**Data layer.** `DataSource` is an abstract class whose public `load()` method fixes the loading steps:
read the raw file, standardise the columns and types, and wrap the result in a `SurveyDataset`. The
read step is the abstract `_read()` method, implemented by `CSVSource`, `ExcelSource`, `JSONSource`
and `StataSource`. `SurveyDataset` holds the pandas DataFrame together with variable labels, value
labels, load warnings, the source name and the `ColumnMap`. It also provides helpers that the rules
use, such as `record_ids`, `has_column()` and `label_for()`.

**Domain layer.** `Submission` represents one interview. `Enumerator` and `Region` represent the units
that are scored. Both inherit from a `ScoredUnit` mixin that provides a validated `quality_score`
property. A `Region` contains `Enumerator` objects, which contain `Submission` objects; this hierarchy
is built by `SurveyDataset.build_hierarchy()` and populated with scores by
`QualityReport.build_hierarchy()`.

**Rules layer.** `ValidationRule` is an abstract class with two abstract methods,
`required_columns(dataset)` and `validate(dataset)`. It stores the rule's id, severity and
description as private attributes exposed through read-only properties, and provides a shared helper,
`_issues()`, that turns a boolean mask of failing rows into `Issue` objects. Six concrete classes
inherit from it directly: `RangeRule`, `MissingValueRule`, `ConsistencyRule`, `SkipLogicRule`,
`DurationRule` and `TimelinessRule`. A second abstract class, `AnomalyDetector`, also inherits from
`ValidationRule` and is the parent of `DuplicateRule`, `OutlierRule` and `IsolationForestRule`. This
gives a three-level hierarchy for the statistical checks. `RuleFactory` maps each `type:` in the YAML
file to a class, validates the settings and returns a `RuleSet`.

**Analytics layer.** `ValidationEngine` holds a collection of rules (composition) and runs them.
`ValidationResult` holds the issues, the rules that ran, the rules that were skipped and the time each
rule took. `QualityScorer`, `ProgressTracker`, `ReportGenerator` and `DetectionEvaluator` each take a
result or report and produce a new one; none of them needs to know which rules exist.

**Presentation layer.** `DashboardApp` defines each page as a method and registers them with
Streamlit's navigation in three sections. `DashboardContext` holds everything a page needs (the
dataset, the result, the quality and progress reports and the active filters), so pages do not
repeat the analysis. `Filters` holds the shared selections.

### 4.4 Object-oriented principles in the design

| Principle | Where it is used | Effect |
|---|---|---|
| **Abstraction** | `DataSource._read()`, `ValidationRule.validate()`, `ValidationRule.required_columns()` and `ErrorInjector.inject()` are abstract | Callers depend on an interface, not on a concrete class |
| **Inheritance** | Four loaders; six rule types; `ValidationRule` → `AnomalyDetector` → three anomaly rules; six error injectors; the `ScoredUnit` mixin | Shared behaviour, such as building `Issue` objects or validating a score, is written once in the base class |
| **Polymorphism** | `ValidationEngine.run()` calls `rule.validate(dataset)` on every rule; `SourceFactory` calls `load()` on any source | The engine runs a range check, a duplicate check and an Isolation Forest in the same loop without knowing which is which |
| **Encapsulation** | Private (name-mangled) attributes with read-only properties in `Submission`, `Enumerator` and `Region`; the `quality_score` setter rejects values outside 0–100; `Issue` is a frozen dataclass; `QualityScorer` rejects negative penalties | Objects cannot be put into an invalid state |
| **Composition** | `Region` contains `Enumerator`s, which contain `Submission`s; the engine holds rules; `ReportGenerator` holds a `QualityReport`; `DashboardApp` holds a `DashboardContext` | Complex behaviour is assembled from simple, separately tested parts |

### 4.5 Design patterns and supporting types

- **Factory.** `SourceFactory` chooses a loader by file extension; `RuleFactory` chooses a rule class
  by the `type:` key. Both expose `register()`, so a new class can be added without editing the
  factory's code.
- **Template Method.** `DataSource.load()` defines the fixed sequence of steps and calls the
  subclass's `_read()` for the one step that differs.
- **Value objects.** `Issue`, `ColumnMap` and `RuleSet` are small immutable or near-immutable objects
  that carry data between layers.
- **Enumerations.** `Severity` (critical, major, minor) and `ProgressStatus` (not started, idle, in
  progress, complete) replace magic strings and carry behaviour: `Severity.parse()` validates input,
  and `ProgressStatus.order` sorts statuses from most to least urgent.
- **Custom exceptions.** `DQError` is the base class for `InvalidFileError` and `RuleConfigError`.
  The dashboard catches `DQError` and shows its message to the user, instead of a stack trace.

### 4.6 Extensibility in practice

The best test of the design came when a timeliness check was added after the core system was
finished. The proposal cited timeliness as a quality dimension, but had no check for it. Adding one
took three steps:

1. write `TimelinessRule`, a `ValidationRule` subclass of about 50 lines that compares
   `submitted_at` with the interview end time;
2. register it with `RuleFactory` under the type `timeliness`; and
3. add five lines to `rules.yaml`.

No change was needed to the engine, the scorer, the report generator or any dashboard page, yet the
new check immediately appeared in the issue counts, the quality scores, the "most common issues"
list, the flagged-record table and the downloadable reports. The Stata loader was added in the same
way, as a fourth `DataSource` subclass with one factory registration. These two additions are direct
evidence that the system is open for extension and closed for modification.

---

## 5. Implementation

### 5.1 Technology

The system is written in Python 3.13 and deployed on Python 3.14. pandas and NumPy are used for
vectorised validation; Streamlit 1.66 and Plotly for the dashboard and charts; PyYAML for the rules;
pyreadstat for Stata files; openpyxl and calamine for Excel; Faker for synthetic names; and
scikit-learn, optionally, for the Isolation Forest. Tests use pytest and pytest-cov. The code base is
about 4,000 lines in `src/` and `app.py` and about 1,560 lines of tests.

### 5.2 Data layer

All four loaders produce an identical `SurveyDataset`, so everything downstream is independent of the
input format. Each format needed specific handling:

- **CSV and JSON** are read with pandas. JSON accepts either a plain list of records or an object
  that wraps one under a common key (`results`, `data`, `records`, `submissions` or `value`), which
  covers the export shapes of KoboToolbox and OData-style APIs.
- **Excel** uses the fast calamine engine when available, with openpyxl as a fallback.
- **Stata** files carry information the other formats lose. Value labels are applied, so that a
  region code of 1 becomes "Central" and rules can be written with readable values. Variable labels
  are kept and used in issue messages, next to each answer when a record is opened on the Flagged
  records page, and in a labels table on the Rules & data page. Stata's extended missing values
  (`.a` to `.z`) are converted to blanks so that they count as missing, and Stata `%tc` and `%td`
  dates are converted to pandas datetimes so that duration and timeliness checks work.

During standardisation, the loader trims column names and text values, generates row IDs for records
that have none, and records any such problems as warnings on the dataset. A corrupt or unreadable file raises
`InvalidFileError` with a message that names the file and the problem.

### 5.3 Rules and configuration

Each entry in `config/rules.yaml` becomes one rule object. Every rule has an `id`, a `type`, an
optional `severity` and `description`, and an `enabled` switch. The configuration used in the
evaluation contains the following checks:

| Type | Count | Examples |
|---|---:|---|
| range | 8 | Respondent age 15–99, household size 1–20, GPS latitude and longitude inside Uganda |
| missing | 2 | Core respondent questions; housing section |
| consistency | 2 | Children under 5 fewer than household size; ever-married respondents at least 18 |
| skip_logic | 2 | `land_acres` answered only if `owns_land` is "Yes"; the same for livestock |
| duration | 1 | Interview between 15 and 180 minutes |
| timeliness | 1 | Uploaded within 72 hours of the interview |
| duplicate | 1 | Identical re-sent forms, or the same household ID submitted twice |
| outlier | 2 | Robust z-score above 4 on log income within region, and on log land size |
| isolation_forest | 1 (off) | Optional multivariate check on four numeric fields |

Consistency rules use a small expression language based on pandas `eval`, with an optional `when`
condition, for example `check: resp_age >= 18` when `marital_status != 'Never married'`. Skip-logic
rules check both directions: a follow-up answered when the gate says it should be skipped, and a
follow-up left blank when it should have been answered.

All rules are vectorised: each one computes a boolean mask over the whole DataFrame in a few pandas
operations instead of looping over rows, which is why 19 checks on 5,000 records take about
0.15 seconds. `RuleFactory` checks the configuration before anything runs: an unknown type, a missing
field, a minimum greater than its maximum or a duplicate rule id raises `RuleConfigError` with the
rule's id in the message.

### 5.4 Anomaly detection

**Duplicates.** `DuplicateRule` hashes every row over all columns except the record ID and the columns
listed in `ignore` (the device instance ID and upload time, which differ when a form is re-sent). Rows
with the same hash as an earlier row are flagged as exact duplicates of that original. If a `key` is
configured, for example the household ID, rows that repeat the key with different answers are flagged
separately. In both cases the first copy is treated as the original, and only later copies are
flagged, so the supervisor knows which record to keep.

**Outliers.** `OutlierRule` supports two methods. The default, `robust_z`, computes
(x − median) / (1.4826 × MAD) within each group, following Iglewicz and Hoaglin [4]. The alternative,
`iqr`, uses Tukey fences. With `log: true` the comparison is made on the logarithm of the value, which
suits skewed amounts such as income. Statistics are computed within the `group_by` column, so incomes
are compared with others in the same region; groups with fewer than 30 values fall back to the
overall distribution, so that a small group does not produce unreliable limits. Each message reports
the value, the typical value for the group and the score, for example: "Monthly income = 9,800,000 is
unusually high in Northern (typical 210,000, score 6.3)". This addresses a risk named in the
proposal, that outlier detection produces unexplained alarms.

**Isolation Forest.** `IsolationForestRule` fits scikit-learn's model on records that are complete for
the chosen fields and flags those predicted as anomalies. Because it always flags roughly the
configured proportion of records, it is disabled by default and intended for exploration.

### 5.5 Validation engine

`ValidationEngine` is deliberately small. It checks at construction that rule ids are unique, then
`run()` loops over the rules. For each rule it first asks for the columns it needs; if any are
missing, the rule is skipped and the reason is recorded, so a survey that lacks GPS columns still gets
all its other checks. Otherwise the rule is run and timed. The result object exposes the issues both
as a list of `Issue` objects and as a DataFrame for analysis.

### 5.6 Quality scoring

`QualityScorer` turns issues into scores that a supervisor can compare:

- **Record score** = max(0, 100 − total penalty), where each issue costs 50 points if critical,
  25 if major and 10 if minor. A record with one critical issue therefore scores 50, and a record
  with two critical issues scores 0. The penalties can be changed when the scorer is created.
- **Enumerator score** is the mean record score of that enumerator's submissions, so an enumerator
  with no issues scores 100. The table also gives submissions, flagged records, flag rate, issues per
  100 submissions and median interview duration. Enumerators are ranked from lowest score to highest,
  with ties broken by flag rate. An enumerator's region is the one they submitted from most often.
- **Region score** is the mean record score of the region's submissions, with the number of
  enumerators, submissions and flag rate.

The overall dataset score is the mean record score. `QualityReport.weakest_enumerators(n)` returns
the bottom of the ranking, which the dashboard highlights.

### 5.7 Field progress

Quality checks show whether the data that has arrived is good; `ProgressTracker` shows whether data
is arriving at all. It reads an optional assignments file of enumerator IDs and targets (validated for
missing columns, negative or non-numeric targets and duplicate IDs). For each enumerator it computes
submissions, completion against target, the date of the last submission and the number of days idle,
measured from the reporting date (by default the date of the latest interview). Each enumerator is
given a status: **Not started** (assigned but nothing received), **Idle** (nothing received for three
days or more), **In progress** or **Complete**. Assigned enumerators with no submissions are kept in
the table, because a silent enumerator is exactly the one a supervisor needs to see. Without an
assignments file, completion is unknown but idle alerts still work.

### 5.8 Reports

`ReportGenerator` writes the issues as a CSV file and as an Excel workbook with six sheets (Summary,
Enumerators, Regions, Issues, Flagged records and Rules), with frozen header rows and sized columns,
and produces a per-enumerator CSV that a supervisor can
send to an interviewer as feedback.

### 5.9 Synthetic data generator

Because real survey data is confidential, a generator was built to produce realistic test data with
known errors, so that detection could be measured exactly.

- It produces 5,000 households across 4 regions, 20 districts and 20 enumerators, with interviews
  between 1 and 21 September 2026. A fixed random seed (42) means the same files are produced every
  time.
- Clean data is generated first, with realistic distributions: income varies by region, children
  under five are fewer than the household size, and follow-up questions follow their gates.
- Errors are then planted by six `ErrorInjector` subclasses (range, consistency, missing value, skip
  logic, duration and outlier), together with duplicates and late uploads: **532 errors (10.6% of
  records) in 8 categories**, one per corrupted record. Each planted error is written to
  `answer_key.csv`.
- Three enumerators (ENUM02, ENUM14 and ENUM15) are made weak, with error rates of 22–30% against
  3–7% for the others, and two (ENUM12 and ENUM18) stop submitting early, so the progress alerts have
  something to show.
- `SurveyExporter` writes the same data as CSV, XLSX, JSON and a labelled Stata DTA file.

The error injectors are themselves an example of the design: `ErrorInjector` is abstract, each
subclass implements `inject()`, and the generator calls them polymorphically.

### 5.10 Dashboard

The dashboard has six pages in three sections, each answering one supervisor question.

| Section | Page | Question it answers | Main features |
|---|---|---|---|
| Monitor | Overview | What needs follow-up? | Clickable workflow tiles (Submissions → With issues → Critical → Clean → Quality score), each opening the page that explains it with filters preset; most common failing checks with a severity label; daily trend; region-by-check heatmap; idle-enumerator banner |
| Monitor | Field progress | Is data arriving? | Completion against target by enumerator and region; idle alert; interviews per day |
| Investigate | Flagged records | Which records, and why? | One row per record with a badge such as "1 critical · 2 major"; selecting a row shows its issues and answers; alternative view by issue |
| Investigate | Enumerators | Who needs supervision? | League table with the weakest three highlighted; per-enumerator feedback download |
| Investigate | Regions | Where are the problems? | Drill-down from region to its enumerators to their records |
| Set up | Rules & data | What was checked, on what? | Rules that ran and were skipped, with reasons; dataset summary and warnings |

Shared filters for region, enumerator, date range, check and severity apply across pages. In the
sidebar users can upload their own survey file, rules file and assignments file; without uploads the
synthetic survey is shown. The theme supports light and dark modes, and the chart colours were checked
for contrast and colour-blind safety in both.

**Performance.** Streamlit reruns the whole script on every interaction. The loaded dataset and the
analysis are cached by file and configuration, so changing a filter does not re-run validation, and
the Excel report (about one second to build) is generated only when its download button is pressed.

**[Figures 6–10: screenshots of the Overview, Field progress, Flagged records, Enumerators and Regions pages]**

### 5.11 Error handling

All expected failures raise a subclass of `DQError`: an unreadable file, an unsupported format, a
malformed rules file, an invalid rule setting, or a bad assignments file. The dashboard catches these
and shows the message in plain language, for example "Could not process the file. Rule
'RNG_hh_size': min (20) is greater than max (1)", instead of a stack trace. Unexpected errors, such as
a YAML syntax error, are caught separately with a general message. A rule that references a column the data does
not have is skipped and listed on the Rules & data page instead of stopping the run.

---

## 6. Testing

### 6.1 Approach

Testing used pytest, with one test file per module and shared fixtures for small datasets. There are
**196 automated tests, all passing, with 95% statement coverage** (2,158 statements, 106 not
executed). Most modules are above 95%; the lowest are the dashboard views (85%), where some branches
only run with particular uploads, and the evaluation module (82%).

### 6.2 Kinds of test

| Kind | What it checks | Example |
|---|---|---|
| Unit tests per rule | Pass, fail and edge cases for each rule type | A range rule flags 14 and 100, not 15 or 99, and ignores blanks |
| Configuration tests | Bad YAML raises `RuleConfigError` with a useful message | Unknown type, min > max, duplicate ids, unknown severity |
| Format round trip | Every format produces the same dataset and the same issues | CSV, XLSX, JSON and DTA of the same survey give identical results |
| Loader error tests | Bad files raise `InvalidFileError` | Empty file, wrong extension, corrupt Excel |
| Stata-specific tests | Labels, extended missing values and dates are handled | `.a` becomes missing; region code 1 becomes "Central" |
| Scoring and progress tests | Formulas and statuses on hand-built data | One critical issue gives 50; an enumerator silent for 4 days is Idle |
| Oracle test of the generator | Data and answer key agree | No clean record fails any check; each planted error fails only its own category |
| Dashboard tests | Every page renders | Streamlit AppTest opens each page and asserts no exceptions; also run on the server under Python 3.14 |

### 6.3 Defects found by testing

- `Severity.parse()` rejected a value that was already a `Severity`. In Python 3.11 the string form
  of a string-based enum changed to include the class name, so `str(Severity.MAJOR)` no longer
  returned "major". The fix returns the value unchanged when it is already a `Severity`.
- After upload times were added to the generator, the exact-duplicate check stopped finding re-sent
  forms, because each copy now had a different upload time. The duplicate rule now ignores the
  upload time and device instance ID. This was caught by the oracle test.

**[Figure 11: `pytest --cov` summary]**

---

## 7. Evaluation

### 7.1 Method

The script `scripts/evaluate.py` generates the synthetic survey (5,000 records, seed 42), loads each of
the four exports, runs the full rule set, and compares the issues with the answer key. A planted error
counts as detected if its record is flagged by a rule of the matching category. A clean record counts
as a false flag if any rule flags it. Times are measured with a high-resolution timer on a standard
laptop.

### 7.2 Results against the proposal targets

| Target (from the proposal) | Result | Met |
|---|---|---|
| At least 90% of planted errors detected | **100%** (532 of 532) in every format | Yes |
| At most 5% of clean records flagged | **0%** (0 of 4,468) | Yes |
| All 5 error categories detected | **All 8** categories detected at 100% | Yes |
| 5,000 records processed in under 10 seconds | Load and validate: CSV 0.42 s, JSON 0.66 s, DTA 0.71 s, XLSX 0.90 s | Yes |
| A supervisor can identify the three weakest enumerators | The ranking gives ENUM14, ENUM02 and ENUM15, exactly the three planted | Yes |

### 7.3 Detection by category

The results were identical in all four formats.

| Category | Planted | Found | Recall |
|---|---:|---:|---:|
| range | 82 | 82 | 100% |
| missing | 81 | 81 | 100% |
| duplicate | 75 | 75 | 100% |
| duration | 63 | 63 | 100% |
| consistency | 60 | 60 | 100% |
| skip_logic | 60 | 60 | 100% |
| timeliness | 60 | 60 | 100% |
| outlier | 51 | 51 | 100% |
| **Total** | **532** | **532** | **100%** |

Validation itself took 0.12–0.15 seconds per format; most of the total time is spent reading the
file, and Excel is the slowest format to read.

**[Figure 12: terminal output of `scripts/evaluate.py`]**

### 7.4 Discussion and threats to validity

The results show that the rules, the engine and the scoring are implemented correctly and consistently
across formats, and that the system is fast enough for daily use on surveys many times this size.
They should not be read as a measure of how the system would perform on real field data:

- **The errors were designed to be found.** The generator plants each error clearly outside the
  configured limits, so 100% recall and 0% false flags are expected when the code is correct. Real
  errors are often subtler: an age of 34 entered as 43 passes every range check.
- **One error per record.** Real records can contain several interacting errors.
- **Outliers.** On real data, genuine extreme values (a very wealthy household) would be flagged, so
  the outlier checks would produce some false positives that a supervisor must review. The robust
  method, log scale and grouping by region reduce this but cannot remove it.
- **Enumerator ranking.** The planted weak enumerators had error rates four to ten times the others.
  In real fieldwork the differences are smaller, and an enumerator with few interviews can rank low
  because of a single error (see Section 9).

A fair conclusion is that the system meets every target set in the proposal, and that its accuracy on
real data remains to be measured on an anonymised survey round (Section 10).

---

## 8. Deployment

The dashboard is deployed on an Ubuntu virtual private server so that it can be opened over the
internet.

- Streamlit runs as a dedicated, unprivileged system user under systemd, which restarts it if it
  fails. The service has a 1.5 GB memory limit and a read-only view of the system.
- nginx sits in front as a reverse proxy, with websocket support (which Streamlit needs) and a 25 MB
  upload limit.
- HTTPS uses a Let's Encrypt certificate that renews automatically; plain HTTP redirects to HTTPS.
- The application is installed from a packaged copy of the project with pinned dependency versions,
  and the dashboard tests were run on the server under Python 3.14 before release.

The public dashboard has no login. This is acceptable because it shows synthetic data only, and
access control was outside the scope of the proposal; a real deployment would need it (Section 10).

---

## 9. Challenges and lessons learned

- **Planted errors interacting.** Adding upload times meant re-sent duplicates also differed in
  upload time, so they stopped being exact duplicates. The fix was to let the duplicate rule ignore
  named columns. The lesson was that test oracles must be revisited whenever the data schema changes.
- **Keeping earlier results stable.** New generator features (upload times and dropouts) draw from a
  second random-number stream, so the existing answers, and the errors already planted in them, did
  not change. This kept earlier test expectations valid.
- **Small samples in scoring.** An enumerator with very few interviews can be ranked weakest because
  of one error. A test that relied on the main dataset was given its own small survey instead, and a
  proper fix is proposed as future work.
- **Dashboard performance.** Streamlit's rerun model meant that, at first, every click re-validated
  the whole dataset. Caching the analysis and building downloads only on demand made interaction
  immediate.
- **Python version changes.** The change in how Python 3.11 converts string enums to text exposed the
  `Severity.parse()` bug, a reminder to test on the version used in deployment.
- **Deployment.** Running two web applications on one server required careful nginx configuration so
  that each site has its own certificate and the default site is chosen explicitly.
- **Design pay-off.** The time spent on abstract base classes and factories early in the project was
  repaid later: the Stata loader, the timeliness rule and the progress tracker were each added in an
  afternoon without touching the core.

---

## 10. Limitations and future work

### 10.1 Limitations

- The system was evaluated on synthetic data only, so there are no real-world accuracy figures.
- Data is uploaded in batches; there is no live connection to ODK, KoboToolbox, SurveyCTO or
  Survey Solutions.
- There are no user accounts or roles, and no way to record that a flag has been reviewed, queried or
  resolved.
- Rules use a simple expression language based on pandas `eval`. Checks that compare several records
  (for example, household members against the household roster) need new rule classes in code.
- Small-sample enumerators can be ranked unfairly.
- The Isolation Forest is disabled by default because it flags a fixed share of records.

### 10.2 Future work

- **Connectors** to data collection servers' APIs for automatic daily pulls, implemented as further
  `DataSource` subclasses.
- **A review workflow** in which supervisors mark each flag as confirmed, queried or resolved, with
  an audit trail.
- **Login and roles**, so that each supervisor sees only their region.
- **Fairer scoring**, for example shrinking scores towards the overall mean for enumerators with few
  interviews, or requiring a minimum number of interviews before ranking.
- **Alerts** to enumerators and supervisors by email or SMS when a record fails a critical check or a
  team goes idle.
- **Evaluation on a real, anonymised survey round**, to measure precision and recall on genuine
  errors and to tune the outlier thresholds.

---

## 11. Conclusion

The project met its main aim and all five specific objectives, and exceeded three of them: it reads
four file formats instead of three, it provides nine check types instead of five, and its dashboard
adds field progress and drill-down beyond the features proposed. Every evaluation target in the
proposal was met, with complete detection of 532 planted errors, no false flags and processing times
well under one second.

The central result for an object-oriented programming course is the design itself. Abstract base
classes for sources and rules, two factories driven by file type and configuration, polymorphic
validation through a single `validate()` interface, encapsulated domain objects and composition in the
analytics layer together made the system genuinely extensible. A new input format, a new kind of
check and a new analysis were each added late in the project without changing the existing core, and
the new check appeared on every page and in every report without any change to the code that displays
them. With live connectors, a review workflow and testing on real data, the same design could support
day-to-day field supervision of a national survey.

---

## References

[1] United Nations, *United Nations National Quality Assurance Frameworks Manual for Official
Statistics*. New York, NY, USA: United Nations, 2019.

[2] P. P. Biemer and L. E. Lyberg, *Introduction to Survey Quality*. Hoboken, NJ, USA: Wiley, 2003.

[3] R. M. Groves, F. J. Fowler, M. P. Couper, J. M. Lepkowski, E. Singer and R. Tourangeau,
*Survey Methodology*, 2nd ed. Hoboken, NJ, USA: Wiley, 2009.

[4] B. Iglewicz and D. C. Hoaglin, *How to Detect and Handle Outliers*. Milwaukee, WI, USA: ASQC
Quality Press, 1993.

[5] F. T. Liu, K. M. Ting and Z.-H. Zhou, "Isolation forest," in *Proc. 8th IEEE Int. Conf. Data
Mining (ICDM)*, Pisa, Italy, 2008, pp. 413–422.

[6] E. Gamma, R. Helm, R. Johnson and J. Vlissides, *Design Patterns: Elements of Reusable
Object-Oriented Software*. Reading, MA, USA: Addison-Wesley, 1994.

[7] Streamlit Inc., "Streamlit documentation," 2026. [Online]. Available: https://docs.streamlit.io

[8] The pandas development team, "pandas documentation," 2026. [Online]. Available:
https://pandas.pydata.org/docs

---

## Appendix A: Extract from `config/rules.yaml`

This extract shows that checks are configured, not coded.

```yaml
- id: RNG_resp_age
  type: range
  field: resp_age
  min: 15
  max: 99
  description: Respondent must be 15-99 years old

- id: CON_married_adult
  type: consistency
  check: resp_age >= 18
  when: marital_status != 'Never married'
  field: marital_status

- id: TIM_upload
  type: timeliness
  max_hours: 72

- id: OUT_income
  type: outlier
  field: monthly_income_ugx
  method: robust_z
  threshold: 4
  group_by: region
  log: true
```

## Appendix B: Running the system

```powershell
.\.venv\Scripts\Activate.ps1
pytest                      # run the tests
python scripts\evaluate.py  # reproduce the evaluation in Chapter 7
streamlit run app.py        # open the dashboard at http://localhost:8501
```

## Appendix C: Figures to insert

1. Layered architecture (Section 4.1)
2. Sequence diagram of one validation run (Section 4.2)
3. UML class diagrams for the data, rules and analytics layers (Section 4.3; update `docs/uml.md`
   with `TimelinessRule`, `ProgressTracker`, `ProgressReport` and `DashboardApp` first)
4. Overview page with tiles and most common issues
5. Field progress page with the idle alert
6. Flagged records page with a selected record
7. Enumerator league table with the weakest three highlighted
8. Regions drill-down
9. Output of `scripts/evaluate.py`
10. `pytest --cov` summary
