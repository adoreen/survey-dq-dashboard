# UML Class Diagrams

Mermaid diagrams. They render on GitHub, and for the report they can be exported to PNG
at <https://mermaid.live>. The rules and analytics layers are added as they are built.

## Data layer (Week 1)

```mermaid
classDiagram
    direction LR

    class DataSource {
        <<abstract>>
        +format_name: str
        +extensions: tuple
        #_columns: ColumnMap
        +load() SurveyDataset
        #_read()* DataFrame, dict
        #_standardise(frame, warnings) DataFrame
    }
    class CSVSource {
        -_delimiter: str
        -_encodings: list
        #_read()
    }
    class ExcelSource {
        -_sheet: str|int
        #_read()
    }
    class JSONSource {
        +WRAPPER_KEYS
        #_read()
    }
    class StataSource {
        -_apply_value_labels: bool
        -_keep_codes: bool
        #_read()
    }
    class SourceFactory {
        -_registry: dict~str, type~
        +register(source_cls)$
        +create(source, name)$ DataSource
        +load(source)$ SurveyDataset
        +supported_extensions()$ list
    }
    class SurveyDataset {
        -_frame: DataFrame
        -_variable_labels: dict
        -_value_labels: dict
        -_warnings: tuple
        +frame
        +source_format
        +label_for(column) str
        +submissions() Iterator~Submission~
        +build_hierarchy() dict~str, Region~
    }
    class ColumnMap {
        <<dataclass>>
        +record_id
        +enumerator_id
        +region
        +start_time
        +end_time
    }

    DataSource <|-- CSVSource
    DataSource <|-- ExcelSource
    DataSource <|-- JSONSource
    DataSource <|-- StataSource
    SourceFactory ..> DataSource : creates
    DataSource ..> SurveyDataset : produces
    SurveyDataset o-- ColumnMap
    DataSource o-- ColumnMap
```

## Domain layer (Week 1)

```mermaid
classDiagram
    direction LR

    class ScoredUnit {
        -__quality_score: float
        +quality_score «property, 0-100 validated»
    }
    class Region {
        -__name: str
        -__enumerators: dict
        +enumerators
        +n_submissions
        +add_enumerator(e)
    }
    class Enumerator {
        -__enumerator_id: str
        -__region: str
        -__submissions: list
        +n_submissions
        +median_duration_minutes
        +add_submission(s)
    }
    class Submission {
        -__record_id: str
        -__start_time
        -__end_time
        -__answers: MappingProxy
        +duration_minutes
        +get(field)
        +is_missing(field) bool
        +from_row(row, columns)$
    }

    ScoredUnit <|-- Region
    ScoredUnit <|-- Enumerator
    Region "1" o-- "*" Enumerator
    Enumerator "1" o-- "*" Submission
```

## Rules and validation engine (Week 2)

```mermaid
classDiagram
    direction LR

    class ValidationRule {
        <<abstract>>
        +rule_type: str
        +default_severity: Severity
        -_rule_id: str
        -_severity: Severity
        +required_columns(dataset)* list
        +validate(dataset)* list~Issue~
        +missing_columns(dataset) list
        #_issues(dataset, mask, field, messages) list~Issue~
    }
    class RangeRule {
        -_field
        -_min
        -_max
    }
    class MissingValueRule {
        -_fields: list
    }
    class ConsistencyRule {
        -_check: str
        -_when: str
    }
    class SkipLogicRule {
        -_gate
        -_values
        -_follow_up
    }
    class DurationRule {
        -_min
        -_max
    }
    class TimelinessRule {
        -_max: hours
        -_submitted
        -_end
    }
    class Severity {
        <<enumeration>>
        CRITICAL
        MAJOR
        MINOR
        +weight
    }
    class Issue {
        <<frozen dataclass>>
        +record_id
        +rule_id
        +rule_type
        +field
        +severity
        +message
    }
    class RuleFactory {
        -_registry: dict
        +register(rule_cls)$
        +create(config)$ ValidationRule
        +load(path)$ RuleSet
    }
    class RuleSet {
        +rules: tuple
        +columns: ColumnMap
    }
    class ValidationEngine {
        -_rules: list
        +run(dataset) ValidationResult
    }
    class ValidationResult {
        +issues: list~Issue~
        +skipped_rules: dict
        +issues_frame
        +flagged_record_ids
        +summary()
    }
    class DetectionEvaluator {
        +evaluate(result) EvaluationReport
    }

    ValidationRule <|-- RangeRule
    ValidationRule <|-- MissingValueRule
    ValidationRule <|-- ConsistencyRule
    ValidationRule <|-- SkipLogicRule
    ValidationRule <|-- DurationRule
    ValidationRule <|-- TimelinessRule
    ValidationRule ..> Issue : creates
    Issue --> Severity
    RuleFactory ..> ValidationRule : creates from rules.yaml
    RuleFactory ..> RuleSet : returns
    ValidationEngine o-- "*" ValidationRule
    ValidationEngine ..> ValidationResult : produces
    DetectionEvaluator ..> ValidationResult : scores
```

## Anomaly detection, scoring and reports (Week 3)

```mermaid
classDiagram
    direction LR

    class ValidationRule {
        <<abstract>>
    }
    class AnomalyDetector {
        <<abstract>>
    }
    class DuplicateRule {
        -_ignore: list
        -_key: list
    }
    class OutlierRule {
        -_field
        -_method: robust_z|iqr
        -_threshold
        -_group_by
        -_log: bool
    }
    class IsolationForestRule {
        -_fields: list
        -_contamination
    }
    ValidationRule <|-- AnomalyDetector
    AnomalyDetector <|-- DuplicateRule
    AnomalyDetector <|-- OutlierRule
    AnomalyDetector <|-- IsolationForestRule

    class QualityScorer {
        -_penalties: dict~Severity, float~
        +score(result) QualityReport
    }
    class QualityReport {
        +records: DataFrame
        +enumerators: DataFrame
        +regions: DataFrame
        +overall_score
        +weakest_enumerators(n) list
        +build_hierarchy() dict~str, Region~
    }
    class ReportGenerator {
        +issues_table(enumerator_id)
        +issues_csv() bytes
        +excel() bytes
        +write(out_dir)
    }
    QualityScorer ..> QualityReport : produces
    QualityReport o-- ValidationResult
    ReportGenerator o-- QualityReport
    QualityReport ..> Region : sets quality_score
```

## Analytics and presentation (Week 3b)

```mermaid
classDiagram
    direction LR

    class ValidationEngine {
        +run(dataset) ValidationResult
    }
    class QualityScorer {
        -_penalties: dict~Severity, float~
        +score(result) QualityReport
    }
    class QualityReport {
        +records
        +enumerators
        +regions
        +weakest_enumerators(n) list
    }
    class ProgressStatus {
        <<enumeration>>
        NOT_STARTED
        IDLE
        IN_PROGRESS
        COMPLETE
    }
    class ProgressTracker {
        -_idle_days: int
        -_roster: DataFrame
        +from_roster(source)$ ProgressTracker
        +track(records, as_of) ProgressReport
    }
    class ProgressReport {
        +enumerators
        +regions
        +idle
        +completion
    }
    class ReportGenerator {
        +issues_csv() bytes
        +excel() bytes
    }
    class Filters {
        <<dataclass>>
        +regions
        +enumerators
        +date_range
        +check_types
        +severities
    }
    class DashboardContext {
        <<dataclass>>
        +result: ValidationResult
        +quality: QualityReport
        +progress: ProgressReport
        +filters: Filters
        +report: ReportGenerator
    }
    class DashboardApp {
        +navigation()
        +overview()
        +field_progress()
        +records()
        +enumerators()
        +regions()
        +rules_and_data()
    }

    ValidationEngine ..> QualityScorer : result scored by
    QualityScorer ..> QualityReport : produces
    ProgressTracker ..> ProgressReport : produces
    ProgressReport --> ProgressStatus
    ReportGenerator o-- QualityReport
    DashboardContext o-- QualityReport
    DashboardContext o-- ProgressReport
    DashboardContext o-- Filters
    DashboardContext ..> ReportGenerator : creates
    DashboardApp o-- DashboardContext
```

## Synthetic data generator

```mermaid
classDiagram
    direction LR

    class ErrorInjector {
        <<abstract>>
        +category: str
        +inject(df, idx)* PlantedError
    }
    ErrorInjector <|-- RangeErrorInjector
    ErrorInjector <|-- ConsistencyErrorInjector
    ErrorInjector <|-- MissingValueInjector
    ErrorInjector <|-- SkipLogicInjector
    ErrorInjector <|-- DurationInjector
    ErrorInjector <|-- OutlierInjector

    class SyntheticSurveyGenerator {
        -_config: GeneratorConfig
        +generate() GeneratedSurvey
    }
    class GeneratedSurvey {
        +data
        +answer_key
        +enumerators
        +summary()
    }
    class SurveyExporter {
        +export(survey, formats) dict
    }
    SyntheticSurveyGenerator ..> ErrorInjector : uses
    SyntheticSurveyGenerator ..> GeneratedSurvey : produces
    SurveyExporter ..> GeneratedSurvey : writes
```

## OOP principles shown so far

| Principle | Where |
|---|---|
| Abstraction | `DataSource._read()`, `ValidationRule.validate()` and `ErrorInjector.inject()` are abstract |
| Inheritance | 4 `DataSource` subclasses, 6 `ValidationRule` subclasses, 3-level `ValidationRule` → `AnomalyDetector` → `OutlierRule`, 6 `ErrorInjector` subclasses, `ScoredUnit` mixin |
| Polymorphism | `ValidationEngine` calls `validate()` on any rule without knowing its type; `load()` works the same whatever the format; the generator calls `inject()` on any injector |
| Encapsulation | Immutable `Issue`; name-mangled private attributes and read-only properties in `Submission`, `Enumerator`, `Region`; validated `quality_score` setter |
| Composition | `Region` → `Enumerator` → `Submission`; `ValidationEngine` holds rules; `ReportGenerator` holds a `QualityReport`; `SurveyDataset` holds a `ColumnMap` |
| Custom exceptions | `InvalidFileError` (bad input), `RuleConfigError` (bad rules.yaml) |
| Template Method | `DataSource.load()` fixes the steps; subclasses fill in `_read()` |
| Factory | `SourceFactory` (loader by file extension) and `RuleFactory` (rule by `type` in rules.yaml); both extend through `register()` |
