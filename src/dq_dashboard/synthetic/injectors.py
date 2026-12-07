"""Error injectors: each subclass plants one category of field data error.

The generator chooses which records to corrupt and hands each one to an injector.
The injector changes the record in place and returns a :class:`PlantedError`
describing what it did, which becomes a row in the answer key.

Adding a new error category means adding a subclass and registering it in
``INJECTORS``, the same pattern the validation rules will follow.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import schema


@dataclass(frozen=True)
class PlantedError:
    """Ground-truth description of one deliberately injected error."""

    record_id: str
    category: str
    field: str
    description: str
    duplicate_of: str | None = None


class ErrorInjector(ABC):
    """Base class for all error injectors."""

    #: answer-key category, one of ``schema.ERROR_CATEGORIES``
    category: str = ""

    def __init__(self, rng: np.random.Generator) -> None:
        self._rng = rng

    @abstractmethod
    def inject(self, df: pd.DataFrame, idx: int) -> PlantedError:
        """Corrupt row ``idx`` of ``df`` in place and describe the change."""

    # helpers ---------------------------------------------------------------
    def _choice(self, options):
        return options[int(self._rng.integers(len(options)))]

    def _error(self, df: pd.DataFrame, idx: int, field: str, description: str) -> PlantedError:
        return PlantedError(df.at[idx, "record_id"], self.category, field, description)


class RangeErrorInjector(ErrorInjector):
    """Values outside the valid range: keying slips, GPS failures, impossible sizes."""

    category = "range"

    def inject(self, df, idx):
        variant = self._choice(["age_high", "age_low", "hh_size", "gps"])
        if variant == "age_high":
            value = int(self._rng.integers(100, 151))
            df.at[idx, "resp_age"] = value
            return self._error(df, idx, "resp_age", f"Respondent age {value} above 99")
        if variant == "age_low":
            value = int(self._rng.integers(1, 10))
            df.at[idx, "resp_age"] = value
            # keep marital status consistent so only the range rule fires
            df.at[idx, "marital_status"] = "Never married"
            return self._error(df, idx, "resp_age", f"Respondent age {value} below 15")
        if variant == "hh_size":
            value = int(self._rng.integers(25, 61))
            df.at[idx, "hh_size"] = value
            return self._error(df, idx, "hh_size", f"Household size {value} above 20")
        df.at[idx, "gps_lat"] = 0.0
        df.at[idx, "gps_lon"] = 0.0
        return self._error(df, idx, "gps_lon", "GPS fix failed (0, 0), outside Uganda")


class ConsistencyErrorInjector(ErrorInjector):
    """Answers that contradict each other."""

    category = "consistency"

    def inject(self, df, idx):
        if self._rng.random() < 0.5:
            hh = int(df.at[idx, "hh_size"])
            value = hh + int(self._rng.integers(0, 2))
            df.at[idx, "children_under5"] = value
            return self._error(df, idx, "children_under5",
                               f"{value} children under 5 in a household of {hh}")
        age = int(self._rng.integers(15, schema.ADULT_AGE))
        status = self._choice(["Married", "Divorced/Separated", "Widowed"])
        df.at[idx, "resp_age"] = age
        df.at[idx, "marital_status"] = status
        return self._error(df, idx, "marital_status", f"Respondent aged {age} recorded as {status}")


class MissingValueInjector(ErrorInjector):
    """Required answers left blank, either one question or a whole section."""

    category = "missing"
    _single_fields = ["resp_age", "resp_sex", "hh_size", "monthly_income_ugx"]

    def inject(self, df, idx):
        if self._rng.random() < 0.35:
            for col in schema.HOUSING_SECTION:
                df.at[idx, col] = None
            return self._error(df, idx, "housing_section", "Housing section left blank")
        field = self._choice(self._single_fields)
        df.at[idx, field] = np.nan if field != "resp_sex" else None
        return self._error(df, idx, field, f"Required field {field} is blank")


class SkipLogicInjector(ErrorInjector):
    """Follow-up questions answered when they should be skipped, or skipped when required."""

    category = "skip_logic"

    def inject(self, df, idx):
        gate, opens, follow = self._choice(schema.SKIP_PATTERNS)
        if df.at[idx, gate] == opens:
            df.at[idx, follow] = np.nan
            return self._error(df, idx, follow, f"{gate}={opens} but {follow} is blank")
        value = (round(float(self._rng.uniform(0.5, 10)), 1) if follow == "land_acres"
                 else int(self._rng.integers(1, 15)))
        df.at[idx, follow] = value
        return self._error(df, idx, follow,
                           f"{gate}={df.at[idx, gate]} but {follow} answered ({value})")


class DurationInjector(ErrorInjector):
    """Implausibly short interviews, or end times before start times."""

    category = "duration"

    def inject(self, df, idx):
        start = df.at[idx, "start_time"]
        if self._rng.random() < 0.8:
            minutes = int(self._rng.integers(2, 10))
            df.at[idx, "end_time"] = start + pd.Timedelta(minutes=minutes)
            return self._error(df, idx, "end_time", f"Interview lasted only {minutes} minutes")
        minutes = int(self._rng.integers(5, 60))
        df.at[idx, "end_time"] = start - pd.Timedelta(minutes=minutes)
        return self._error(df, idx, "end_time", f"End time {minutes} minutes before start time")


class OutlierInjector(ErrorInjector):
    """Values inside the valid range but far from the rest of the distribution."""

    category = "outlier"

    def inject(self, df, idx):
        owns_land = df.at[idx, "owns_land"] == "Yes"
        if not owns_land or self._rng.random() < 0.7:
            region = df.at[idx, "region"]
            median = schema.BASE_MONTHLY_INCOME * schema.REGION_INCOME_FACTOR[region]
            value = int(round(median * self._rng.uniform(25, 60), -3))
            df.at[idx, "monthly_income_ugx"] = value
            return self._error(df, idx, "monthly_income_ugx",
                               f"Income {value:,} UGX is 25-60x the {region} median")
        value = round(float(self._rng.uniform(200, 800)), 1)
        df.at[idx, "land_acres"] = value
        return self._error(df, idx, "land_acres", f"Land holding of {value} acres")


INJECTORS: dict[str, type[ErrorInjector]] = {
    cls.category: cls
    for cls in (RangeErrorInjector, ConsistencyErrorInjector, MissingValueInjector,
                SkipLogicInjector, DurationInjector, OutlierInjector)
}
