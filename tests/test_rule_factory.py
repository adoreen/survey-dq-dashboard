"""Tests for RuleFactory and rules.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest

from dq_dashboard.exceptions import RuleConfigError
from dq_dashboard.rules import RangeRule, RuleFactory, ValidationRule

RULES_YAML = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"


def test_project_rules_file_loads():
    ruleset = RuleFactory.load(RULES_YAML)
    assert len(ruleset) == 19  # isolation_forest entry is disabled
    assert {r.rule_type for r in ruleset.rules} == set(RuleFactory.rule_types()) - {"isolation_forest"}
    assert ruleset.columns.record_id == "record_id"


def test_create_builds_the_right_class():
    rule = RuleFactory.create({"id": "A", "type": "range", "field": "age", "max": 99})
    assert isinstance(rule, RangeRule) and rule.rule_id == "A"


def test_disabled_rules_are_skipped():
    ruleset = RuleFactory.from_dict({"rules": [
        {"id": "A", "type": "range", "field": "x", "max": 1},
        {"id": "B", "type": "range", "field": "x", "max": 1, "enabled": False},
    ]})
    assert [r.rule_id for r in ruleset.rules] == ["A"]


def test_custom_columns_section():
    ruleset = RuleFactory.from_dict({"columns": {"record_id": "KEY"},
                                     "rules": [{"id": "A", "type": "missing", "fields": "x"}]})
    assert ruleset.columns.record_id == "KEY"


@pytest.mark.parametrize("config, message", [
    ({"rules": [{"type": "range", "field": "x", "max": 1}]}, "without an 'id'"),
    ({"rules": [{"id": "A", "type": "regex", "field": "x"}]}, "unknown type 'regex'"),
    ({"rules": [{"id": "A", "type": "range", "field": "x", "maximum": 1}]}, "unknown setting"),
    ({"rules": [{"id": "A", "type": "range", "max": 1}]}, "missing required setting"),
    ({"rules": [{"id": "A", "type": "range", "field": "x", "max": 1},
                {"id": "A", "type": "range", "field": "y", "max": 1}]}, "Duplicate rule id"),
    ({"rules": []}, "non-empty list"),
    ({"rules": ["not a mapping"]}, "must be a mapping"),
    ({"rule": []}, "Unknown top-level"),
    ({"columns": {"household": "hh"}, "rules": [{"id": "A", "type": "missing", "fields": "x"}]},
     "Unknown column roles"),
    ([1, 2], "must be a mapping"),
])
def test_bad_config_raises_rule_config_error(config, message):
    with pytest.raises(RuleConfigError, match=message):
        RuleFactory.from_dict(config)


def test_bad_yaml_and_missing_file(tmp_path):
    bad = tmp_path / "rules.yaml"
    bad.write_text("rules: [\n  - id: A\n    type: range\n  oops")
    with pytest.raises(RuleConfigError, match="not valid YAML"):
        RuleFactory.load(bad)
    with pytest.raises(RuleConfigError, match="not found"):
        RuleFactory.load(tmp_path / "missing.yaml")


def test_register_new_rule_type():
    class EvenRule(ValidationRule):
        rule_type = "even"

        def __init__(self, rule_id, *, field, **kw):
            super().__init__(rule_id, **kw)
            self._field = field

        def required_columns(self, dataset):
            return [self._field]

        def validate(self, dataset):
            mask = dataset.frame[self._field] % 2 == 1
            return self._issues(dataset, mask, self._field, ("odd" for _ in range(mask.sum())))

    RuleFactory.register(EvenRule)
    try:
        rule = RuleFactory.create({"id": "E", "type": "even", "field": "n"})
        assert isinstance(rule, EvenRule)
    finally:
        RuleFactory._registry.pop("even")
