"""ProgressTracker: field progress against assigned workloads, and idle-enumerator alerts.

Quality checks say whether the data that arrived is good. Progress says whether the data
is arriving at all: how much of each enumerator's assignment is done, and who has stopped
sending submissions. Both are needed to manage fieldwork.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import IO

import pandas as pd

from ..exceptions import InvalidFileError

UNKNOWN = "Unknown"


class ProgressStatus(str, Enum):
    """Where an enumerator's fieldwork stands. Listed from most to least urgent."""

    NOT_STARTED = "Not started"
    IDLE = "Idle"
    IN_PROGRESS = "In progress"
    COMPLETE = "Complete"

    @property
    def order(self) -> int:
        return list(ProgressStatus).index(self)


@dataclass
class ProgressReport:
    """Progress tables, sorted so the units that need attention come first."""

    enumerators: pd.DataFrame  # enumerator_id, region, submissions, target, completion, last_submission, days_idle, status
    regions: pd.DataFrame      # region, enumerators, submissions, target, completion, idle, last_submission
    as_of: pd.Timestamp
    idle_days: int
    has_targets: bool

    @property
    def idle(self) -> pd.DataFrame:
        """Enumerators with no submission for ``idle_days`` days or more (or none at all)."""
        stalled = {ProgressStatus.IDLE.value, ProgressStatus.NOT_STARTED.value}
        return self.enumerators[self.enumerators["status"].isin(stalled)]

    @property
    def submissions(self) -> int:
        return int(self.enumerators["submissions"].sum())

    @property
    def target(self) -> int | None:
        return int(self.enumerators["target"].sum()) if self.has_targets else None

    @property
    def completion(self) -> float | None:
        """Overall share of the assigned workload collected so far (None without targets)."""
        return self.submissions / self.target if self.has_targets and self.target else None


class ProgressTracker:
    """Measures each enumerator's progress against a target and flags idle enumerators.

    ``targets`` maps enumerator ID to the number of interviews assigned. It is optional:
    without it, completion is unknown but idle alerts still work.
    """

    def __init__(self, targets: Mapping[str, int] | pd.DataFrame | None = None, *,
                 idle_days: int = 3) -> None:
        if idle_days < 1:
            raise ValueError("idle_days must be at least 1")
        self._idle_days = int(idle_days)
        self._roster = self._normalise(targets)

    # ------------------------------------------------------------------ construction
    @classmethod
    def from_roster(cls, source: str | Path | IO[bytes], *, idle_days: int = 3) -> ProgressTracker:
        """Read a CSV with ``enumerator_id`` and ``target`` columns (``region`` optional)."""
        try:
            roster = pd.read_csv(source)
        except Exception as exc:  # noqa: BLE001 - any parse failure is a bad file for the user
            raise InvalidFileError(f"Could not read the assignments file: {exc}") from exc
        return cls(roster, idle_days=idle_days)

    @staticmethod
    def _normalise(targets) -> pd.DataFrame | None:
        if targets is None:
            return None
        if isinstance(targets, Mapping):
            targets = pd.DataFrame({"enumerator_id": list(targets), "target": list(targets.values())})
        missing = {"enumerator_id", "target"} - set(targets.columns)
        if missing:
            raise InvalidFileError(f"Assignments need the column(s) {sorted(missing)}; "
                                   f"found {list(targets.columns)}")
        roster = targets.copy()
        roster["enumerator_id"] = roster["enumerator_id"].astype(str).str.strip()
        roster["target"] = pd.to_numeric(roster["target"], errors="coerce")
        if roster["target"].isna().any() or (roster["target"] < 0).any():
            raise InvalidFileError("Every target must be a whole number of interviews, 0 or more")
        if roster["enumerator_id"].duplicated().any():
            dup = roster.loc[roster["enumerator_id"].duplicated(), "enumerator_id"].iat[0]
            raise InvalidFileError(f"Enumerator '{dup}' appears more than once in the assignments")
        keep = ["enumerator_id", "target"] + (["region"] if "region" in roster else [])
        return roster[keep]

    @property
    def idle_days(self) -> int:
        return self._idle_days

    @property
    def has_targets(self) -> bool:
        return self._roster is not None

    # ------------------------------------------------------------------ main step
    def track(self, records: pd.DataFrame, as_of: pd.Timestamp | None = None, *,
              regions: list[str] | None = None,
              enumerators: list[str] | None = None) -> ProgressReport:
        """``records`` needs enumerator_id, region and start_time (QualityReport.records has them).

        ``as_of`` is the reporting date; it defaults to the latest interview in ``records``.
        ``regions`` and ``enumerators`` restrict the tables to a dashboard selection;
        assigned enumerators with no submissions yet are kept, so they are not missed.
        """
        times = pd.to_datetime(records["start_time"], errors="coerce")
        if as_of is None:
            as_of = times.max() if times.notna().any() else pd.Timestamp.now()
        as_of = pd.Timestamp(as_of)

        work = records.assign(_t=times)
        grouped = work.groupby("enumerator_id")
        table = pd.DataFrame({
            "region": grouped["region"].agg(lambda s: s.mode().iat[0]),
            "submissions": grouped.size(),
            "last_submission": grouped["_t"].max(),
        })

        if self._roster is not None:  # outer join: assigned enumerators with no data still show
            roster = self._roster.set_index("enumerator_id")
            table = table.join(roster[["target"]], how="outer")
            if "region" in roster:
                table["region"] = table["region"].fillna(roster["region"])
        else:
            table["target"] = float("nan")

        table["region"] = table["region"].fillna(UNKNOWN)
        if regions:
            table = table[table["region"].isin(regions)]
        if enumerators:
            table = table[table.index.isin(enumerators)]
        table["submissions"] = table["submissions"].fillna(0).astype(int)
        table["completion"] = table["submissions"] / table["target"].where(table["target"] > 0)
        last_day = table["last_submission"].dt.normalize()
        table["days_idle"] = (as_of.normalize() - last_day).dt.days
        table["status"] = [self._status(r) for r in table.itertuples()]

        table = (table.rename_axis("enumerator_id").reset_index()
                 .assign(_o=lambda d: d["status"].map(lambda s: ProgressStatus(s).order))
                 .sort_values(["_o", "completion", "days_idle"], ascending=[True, True, False],
                              na_position="last")
                 .drop(columns="_o").reset_index(drop=True))
        cols = ["enumerator_id", "region", "submissions", "target", "completion",
                "last_submission", "days_idle", "status"]
        enumerators = table[cols]
        return ProgressReport(enumerators, self._regions(enumerators), as_of,
                              self._idle_days, self.has_targets)

    # ------------------------------------------------------------------ helpers
    def _status(self, row) -> str:
        if row.submissions == 0:
            return ProgressStatus.NOT_STARTED.value
        if self.has_targets and pd.notna(row.completion) and row.completion >= 1:
            return ProgressStatus.COMPLETE.value
        if pd.notna(row.days_idle) and row.days_idle >= self._idle_days:
            return ProgressStatus.IDLE.value
        return ProgressStatus.IN_PROGRESS.value

    def _regions(self, enumerators: pd.DataFrame) -> pd.DataFrame:
        stalled = enumerators["status"].isin([ProgressStatus.IDLE.value,
                                              ProgressStatus.NOT_STARTED.value])
        grouped = enumerators.assign(_idle=stalled).groupby("region")
        regions = pd.DataFrame({
            "enumerators": grouped.size(),
            "submissions": grouped["submissions"].sum(),
            "target": grouped["target"].sum(min_count=1),
            "idle": grouped["_idle"].sum().astype(int),
            "last_submission": grouped["last_submission"].max(),
        })
        regions["completion"] = regions["submissions"] / regions["target"].where(regions["target"] > 0)
        regions = regions.rename_axis("region").reset_index()
        return regions.sort_values(["completion", "idle"], ascending=[True, False],
                                   na_position="last").reset_index(drop=True)[
            ["region", "enumerators", "submissions", "target", "completion", "idle",
             "last_submission"]]
