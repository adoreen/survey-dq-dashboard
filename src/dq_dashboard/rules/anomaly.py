"""Anomaly detection: checks that judge a record against the other records.

``AnomalyDetector`` is an abstract ValidationRule. Its subclasses are configured in
rules.yaml like any other rule and run through the same engine.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..exceptions import RuleConfigError
from .base import Severity, ValidationRule, fmt

MAD_TO_SD = 1.4826  # makes the median absolute deviation comparable to a standard deviation


class AnomalyDetector(ValidationRule):
    """Base class for statistical checks (duplicates, outliers)."""

    default_severity = Severity.MAJOR

    @staticmethod
    def _list(value) -> list[str]:
        if value is None:
            return []
        return [value] if isinstance(value, str) else [str(v) for v in value]


# --------------------------------------------------------------------------- duplicates
class DuplicateRule(AnomalyDetector):
    """Repeated submissions.

    * exact: every answer is the same as an earlier record (``ignore`` lists columns
      that may differ, such as a device instance ID)
    * key: the same household ``key`` was submitted again with different answers

    The first copy is treated as the original. Only later copies are flagged.
    """

    rule_type = "duplicate"

    def __init__(self, rule_id, *, ignore=None, key=None, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._ignore = self._list(ignore)
        self._key = self._list(key)

    def required_columns(self, dataset):
        return list(self._key)

    def _default_description(self):
        text = "identical submissions"
        return text + (f"; repeated {', '.join(self._key)}" if self._key else "")

    def validate(self, dataset):
        frame, ids = dataset.frame, dataset.record_ids
        skip = set(self._ignore) | {dataset.columns.record_id}
        compare = [c for c in frame.columns if c not in skip]

        row_hash = pd.util.hash_pandas_object(frame[compare], index=False)
        exact = row_hash.duplicated(keep="first")
        original = ids.groupby(row_hash).transform("first")
        issues = self._issues(dataset, exact, self._key[0] if self._key else compare[0],
                              (f"Same answers as {o}" for o in original[exact]))

        if self._key:
            has_key = frame[self._key].notna().all(axis=1)
            key_hash = pd.util.hash_pandas_object(frame[self._key], index=False)
            repeated = key_hash.duplicated(keep="first") & has_key & ~exact
            first = ids.groupby(key_hash).transform("first")
            label = ", ".join(self._key)
            values = frame.loc[repeated, self._key].astype(str).agg(", ".join, axis=1)
            issues += self._issues(
                dataset, repeated, self._key[0],
                (f"{label} {v} was already submitted as {o} with different answers"
                 for v, o in zip(values, first[repeated])))
        return issues


# --------------------------------------------------------------------------- outliers
class OutlierRule(AnomalyDetector):
    """A value far from the typical value, compared within ``group_by`` (for example region).

    Methods:

    * ``robust_z`` (default): distance from the median in robust standard deviations
      (median absolute deviation). ``threshold`` is in those units (default 3.5).
    * ``iqr``: distance beyond the quartiles in multiples of the interquartile range
      (Tukey fences). ``threshold`` is the multiplier (default 3).

    ``log: true`` compares values on a log scale, which suits skewed amounts such as
    income. Groups smaller than ``min_group_size`` use the overall distribution.
    """

    rule_type = "outlier"
    METHODS = ("robust_z", "iqr")

    def __init__(self, rule_id, *, field: str, method: str = "robust_z",
                 threshold: float | None = None, group_by: str | None = None,
                 log: bool = False, min_group_size: int = 30, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        if method not in self.METHODS:
            raise RuleConfigError(f"Rule '{self.rule_id}': method must be one of {self.METHODS}")
        self._field, self._method, self._group_by = field, method, group_by
        self._threshold = float(threshold if threshold is not None
                                else (3.5 if method == "robust_z" else 3.0))
        if self._threshold <= 0:
            raise RuleConfigError(f"Rule '{self.rule_id}': threshold must be positive")
        self._log = bool(log)
        self._min_group_size = int(min_group_size)

    def required_columns(self, dataset):
        return [self._field] + ([self._group_by] if self._group_by else [])

    def _default_description(self):
        by = f" within {self._group_by}" if self._group_by else ""
        return f"{self._field} unusual{by} ({self._method} > {fmt(self._threshold)})"

    # -- scoring ------------------------------------------------------------
    def _scores(self, values: pd.Series, groups: pd.Series) -> tuple[pd.Series, pd.Series]:
        """Return (score, typical value) for every row, using group or overall statistics."""
        grouped = self._stats(values, groups)
        overall = self._stats(values, pd.Series("all", index=values.index))
        big = values.groupby(groups).transform("count") >= self._min_group_size
        score = grouped[0].where(big, overall[0])
        typical = grouped[1].where(big, overall[1])
        return score, typical

    def _stats(self, values: pd.Series, keys: pd.Series) -> tuple[pd.Series, pd.Series]:
        by = values.groupby(keys)
        median = by.transform("median")
        if self._method == "robust_z":
            mad = (values - median).abs().groupby(keys).transform("median") * MAD_TO_SD
            return (values - median) / mad.replace(0, np.nan), median
        q1, q3 = by.transform(lambda s: s.quantile(0.25)), by.transform(lambda s: s.quantile(0.75))
        iqr = (q3 - q1).replace(0, np.nan)
        score = np.where(values > q3, (values - q3) / iqr,
                         np.where(values < q1, (values - q1) / iqr, 0.0))
        return pd.Series(score, index=values.index), median

    def validate(self, dataset):
        frame = dataset.frame
        raw = pd.to_numeric(frame[self._field], errors="coerce").astype("float64")
        values = np.log(raw.where(raw > 0)) if self._log else raw
        groups = (frame[self._group_by].fillna("Unknown") if self._group_by
                  else pd.Series("all", index=frame.index))
        score, typical = self._scores(values, groups)
        mask = score.abs() > self._threshold

        label = dataset.label_for(self._field)
        typical_raw = np.exp(typical) if self._log else typical

        def describe(v, s, t, g):
            where = f" in {g}" if self._group_by else ""
            return (f"{label} = {fmt(v)} is unusually {'high' if s > 0 else 'low'}{where} "
                    f"(typical {fmt(round(t, 1))}, score {s:.1f})")

        messages = (describe(v, s, t, g) for v, s, t, g in
                    zip(raw[mask], score[mask], typical_raw[mask], groups[mask]))
        return self._issues(dataset, mask, self._field, messages)


class IsolationForestRule(AnomalyDetector):
    """Unusual combinations of several numeric answers (scikit-learn Isolation Forest).

    Optional and multivariate: it flags about ``contamination`` of the complete records,
    so it suits exploration more than routine checking.
    """

    rule_type = "isolation_forest"
    default_severity = Severity.MINOR

    def __init__(self, rule_id, *, fields, contamination: float = 0.01,
                 random_state: int = 0, **kwargs) -> None:
        super().__init__(rule_id, **kwargs)
        self._fields = self._list(fields)
        if len(self._fields) < 2:
            raise RuleConfigError(f"Rule '{self.rule_id}': give at least two fields")
        if not 0 < contamination < 0.5:
            raise RuleConfigError(f"Rule '{self.rule_id}': contamination must be between 0 and 0.5")
        self._contamination = contamination
        self._random_state = random_state

    def required_columns(self, dataset):
        return list(self._fields)

    def validate(self, dataset):
        try:
            from sklearn.ensemble import IsolationForest
        except ImportError:  # pragma: no cover
            raise RuleConfigError("isolation_forest rules need scikit-learn installed") from None
        X = dataset.frame[self._fields].apply(pd.to_numeric, errors="coerce")
        complete = X.notna().all(axis=1)
        mask = pd.Series(False, index=X.index)
        if complete.sum() >= 50:
            model = IsolationForest(contamination=self._contamination,
                                    random_state=self._random_state)
            mask[complete] = model.fit_predict(X[complete]) == -1
        cols = ", ".join(self._fields)
        return self._issues(dataset, mask, self._fields[0],
                            (f"Unusual combination of {cols}" for _ in range(int(mask.sum()))))
