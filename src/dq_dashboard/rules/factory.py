"""RuleFactory: builds rule objects from rules.yaml."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..data import ColumnMap
from ..exceptions import RuleConfigError
from .anomaly import DuplicateRule, IsolationForestRule, OutlierRule
from .base import ValidationRule
from .types import (ConsistencyRule, DurationRule, MissingValueRule, RangeRule, SkipLogicRule,
                    TimelinessRule)

TOP_LEVEL_KEYS = {"version", "columns", "rules"}
COMMON_KEYS = {"id", "type", "severity", "description", "enabled"}


@dataclass(frozen=True)
class RuleSet:
    """Everything rules.yaml defines: the rules plus the key column names."""

    rules: tuple[ValidationRule, ...]
    columns: ColumnMap = field(default_factory=ColumnMap)
    source: str | None = None

    def __len__(self) -> int:
        return len(self.rules)


class RuleFactory:
    """Creates ValidationRule objects from configuration dictionaries.

    New rule types are added with ``register``; the factory and the engine need no
    other change.
    """

    _registry: dict[str, type[ValidationRule]] = {}

    @classmethod
    def register(cls, rule_cls: type[ValidationRule]) -> type[ValidationRule]:
        if not rule_cls.rule_type:
            raise ValueError(f"{rule_cls.__name__} has no rule_type")
        cls._registry[rule_cls.rule_type] = rule_cls
        return rule_cls

    @classmethod
    def rule_types(cls) -> list[str]:
        return sorted(cls._registry)

    @classmethod
    def create(cls, config: Mapping[str, Any]) -> ValidationRule:
        """Build one rule from a dict such as ``{"id": "R1", "type": "range", ...}``."""
        if not isinstance(config, Mapping):
            raise RuleConfigError(f"Each rule must be a mapping of settings, got {config!r}")
        settings = dict(config)
        rule_id = settings.pop("id", None)
        rule_type = settings.pop("type", None)
        settings.pop("enabled", None)
        if not rule_id:
            raise RuleConfigError(f"Rule without an 'id': {dict(config)}")
        if rule_type not in cls._registry:
            raise RuleConfigError(f"Rule '{rule_id}': unknown type '{rule_type}'. "
                                  f"Available: {', '.join(cls.rule_types())}")
        rule_cls = cls._registry[rule_type]
        cls._check_settings(rule_id, rule_cls, settings)
        return rule_cls(rule_id, **settings)

    @classmethod
    def load(cls, path: str | Path) -> RuleSet:
        """Read rules.yaml and build a RuleSet. Raises RuleConfigError on any problem."""
        path = Path(path)
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise RuleConfigError(f"Rules file not found: {path}") from None
        except yaml.YAMLError as exc:
            raise RuleConfigError(f"{path.name} is not valid YAML: {exc}") from exc
        return cls.from_dict(data, source=path.name)

    @classmethod
    def from_dict(cls, data: Any, source: str | None = None) -> RuleSet:
        if not isinstance(data, Mapping):
            raise RuleConfigError("Rules configuration must be a mapping with a 'rules' list")
        unknown = set(data) - TOP_LEVEL_KEYS
        if unknown:
            raise RuleConfigError(f"Unknown top-level setting(s): {sorted(unknown)}")
        entries = data.get("rules")
        if not isinstance(entries, list) or not entries:
            raise RuleConfigError("'rules' must be a non-empty list")

        try:
            columns = ColumnMap.from_dict(data.get("columns") or {})
        except (TypeError, ValueError) as exc:
            raise RuleConfigError(f"'columns': {exc}") from exc

        rules: list[ValidationRule] = []
        seen: set[str] = set()
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get("enabled", True) is False:
                continue
            rule = cls.create(entry)
            if rule.rule_id in seen:
                raise RuleConfigError(f"Duplicate rule id '{rule.rule_id}'")
            seen.add(rule.rule_id)
            rules.append(rule)
        return RuleSet(tuple(rules), columns, source)

    @staticmethod
    def _check_settings(rule_id: str, rule_cls: type[ValidationRule], settings: dict) -> None:
        """Turn unknown or missing settings into clear RuleConfigErrors (not TypeErrors)."""
        params = inspect.signature(rule_cls.__init__).parameters.values()
        own = {p.name: p for p in params if p.kind is inspect.Parameter.KEYWORD_ONLY}
        allowed = set(own) | (COMMON_KEYS - {"id", "type", "enabled"})
        unknown = set(settings) - allowed
        if unknown:
            raise RuleConfigError(f"Rule '{rule_id}' ({rule_cls.rule_type}): unknown setting(s) "
                                  f"{sorted(unknown)}; allowed: {sorted(allowed)}")
        required = {n for n, p in own.items() if p.default is inspect.Parameter.empty}
        missing = required - set(settings)
        if missing:
            raise RuleConfigError(f"Rule '{rule_id}' ({rule_cls.rule_type}): missing required "
                                  f"setting(s) {sorted(missing)}")


for _rule in (RangeRule, MissingValueRule, ConsistencyRule, SkipLogicRule, DurationRule,
              TimelinessRule, DuplicateRule, OutlierRule, IsolationForestRule):
    RuleFactory.register(_rule)
