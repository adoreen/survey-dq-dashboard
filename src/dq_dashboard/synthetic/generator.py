"""Synthetic household survey generator with deliberately planted errors.

Usage::

    survey = SyntheticSurveyGenerator(GeneratorConfig(n_records=5000, seed=42)).generate()
    survey.data          # the survey records, as an enumerator export would look
    survey.answer_key    # one row per planted error (the ground truth for evaluation)
    survey.enumerators   # roster: who is weak, who stopped early, and each one's target

The same seed always produces the same dataset. Field-progress features (upload times,
targets, enumerators who stop working part-way) draw from a second random stream, so
they do not disturb the values of the core survey answers.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from faker import Faker

from . import schema
from .injectors import INJECTORS, PlantedError

ENUMERATOR_NAMES = [
    "Akello Grace", "Okello Denis", "Nakato Sarah", "Mugisha Brian", "Atim Esther",
    "Ssempijja Ivan", "Namubiru Joan", "Tumusiime Allan", "Auma Christine", "Kato Ronald",
    "Nabirye Prossy", "Byaruhanga Peter", "Achen Brenda", "Wasswa Moses", "Kyomuhendo Ruth",
    "Odongo Patrick", "Nansubuga Mary", "Ainomugisha Eric", "Lamwaka Harriet", "Mukasa Joseph",
]


@dataclass
class GeneratorConfig:
    """Settings for one synthetic dataset."""

    n_records: int = 5000
    seed: int = 42
    n_weak_enumerators: int = 3
    normal_error_rate: tuple[float, float] = (0.03, 0.07)
    weak_error_rate: tuple[float, float] = (0.22, 0.30)
    duplicate_rate: float = 0.015
    late_upload_rate: float = 0.012
    #: enumerators who stop submitting part-way through fieldwork (a teammate takes over)
    n_dropout_enumerators: int = 2
    dropout_day: tuple[int, int] = (8, 13)
    category_weights: dict[str, float] = field(default_factory=lambda: {
        "range": 0.20, "consistency": 0.15, "missing": 0.20,
        "skip_logic": 0.15, "duration": 0.15, "outlier": 0.15,
    })

    def __post_init__(self) -> None:
        if self.n_records < 100:
            raise ValueError("n_records must be at least 100")
        if not 0 <= self.n_dropout_enumerators <= len(schema.REGIONS):
            raise ValueError("n_dropout_enumerators must be between 0 and one per region")
        unknown = set(self.category_weights) - set(INJECTORS)
        if unknown:
            raise ValueError(f"No injector for categories: {sorted(unknown)}")


@dataclass
class GeneratedSurvey:
    """Output of the generator: the data plus its ground truth."""

    data: pd.DataFrame
    answer_key: pd.DataFrame
    enumerators: pd.DataFrame
    config: GeneratorConfig

    @property
    def clean_record_ids(self) -> set[str]:
        """Records with no planted error (duplicate originals count as clean)."""
        return set(self.data["record_id"]) - set(self.answer_key["record_id"])

    def summary(self) -> str:
        counts = self.answer_key["category"].value_counts()
        lines = [
            f"Records:            {len(self.data):,}",
            f"Regions:            {self.data['region'].nunique()}",
            f"Enumerators:        {self.data['enumerator_id'].nunique()}",
            f"Records with errors:{len(self.answer_key):>6,} "
            f"({len(self.answer_key) / len(self.data):.1%})",
        ]
        lines += [f"  {cat:<17}{counts.get(cat, 0):>6,}" for cat in schema.ERROR_CATEGORIES]
        weak = self.enumerators.loc[self.enumerators["is_weak"], "enumerator_id"]
        lines.append(f"Weak enumerators:   {', '.join(weak)}")
        stopped = self.enumerators[self.enumerators["last_day_worked"] != ""]
        lines.append("Stopped early:      " + (", ".join(
            f"{r.enumerator_id} (last day {r.last_day_worked})" for r in stopped.itertuples())
            or "none"))
        return "\n".join(lines)


class SyntheticSurveyGenerator:
    """Builds a clean household survey, then corrupts a known subset of records."""

    def __init__(self, config: GeneratorConfig | None = None) -> None:
        self._config = config or GeneratorConfig()
        self._rng = np.random.default_rng(self._config.seed)
        # second, independent stream for workload, dropouts and upload times
        self._rng2 = np.random.default_rng(np.random.SeedSequence([self._config.seed, 1]))
        self._faker = Faker()
        self._faker.seed_instance(self._config.seed)

    # ------------------------------------------------------------------ public
    def generate(self) -> GeneratedSurvey:
        cfg = self._config
        enumerators = self._build_enumerators()
        n_dup = int(round(cfg.n_records * cfg.duplicate_rate))
        df = self._build_clean_records(cfg.n_records - n_dup, enumerators)

        planted = self._inject_errors(df, enumerators)
        df, dup_errors = self._add_duplicates(df, enumerators, planted, n_dup)
        planted += dup_errors
        planted += self._add_upload_times(df, enumerators, planted)

        answer_key = pd.DataFrame([e.__dict__ for e in planted],
                                  columns=["record_id", "category", "field", "description",
                                           "duplicate_of"])
        answer_key = answer_key.sort_values("record_id", ignore_index=True)
        roster = enumerators.drop(columns="stop_day")
        return GeneratedSurvey(df[schema.COLUMNS], answer_key, roster, cfg)

    # ------------------------------------------------------------------ steps
    def _build_enumerators(self) -> pd.DataFrame:
        cfg, rng = self._config, self._rng
        rows = []
        for r, (region, districts) in enumerate(schema.REGIONS.items()):
            for d, district in enumerate(list(districts)[: schema.ENUMERATORS_PER_REGION]):
                k = r * schema.ENUMERATORS_PER_REGION + d
                rows.append({"enumerator_id": f"ENUM{k + 1:02d}", "name": ENUMERATOR_NAMES[k],
                             "region": region, "district": district})
        enum = pd.DataFrame(rows)
        weak = rng.choice(len(enum), size=cfg.n_weak_enumerators, replace=False)
        enum["is_weak"] = False
        enum.loc[weak, "is_weak"] = True
        enum["error_rate"] = np.where(enum["is_weak"],
                                      rng.uniform(*cfg.weak_error_rate, len(enum)),
                                      rng.uniform(*cfg.normal_error_rate, len(enum))).round(3)
        return self._plan_workload(enum)

    def _plan_workload(self, enum: pd.DataFrame) -> pd.DataFrame:
        """Give everyone a target and choose who stops early (at most one per region)."""
        cfg, rng = self._config, self._rng2
        share = cfg.n_records / len(enum)
        enum["target"] = (share * rng.uniform(*schema.TARGET_FACTOR, len(enum))).round(-1).astype(int)
        enum["stop_day"] = pd.array([pd.NA] * len(enum), dtype="Int64")
        for region in rng.permutation(enum["region"].unique())[: cfg.n_dropout_enumerators]:
            pool = enum.index[(enum["region"] == region) & ~enum["is_weak"]]
            k = int(rng.choice(pool))
            enum.loc[k, "stop_day"] = int(rng.integers(cfg.dropout_day[0], cfg.dropout_day[1] + 1))
        start = pd.Timestamp(schema.FIELDWORK_START)
        enum["last_day_worked"] = [
            "" if pd.isna(d) else (start + pd.Timedelta(days=int(d) - 1)).date().isoformat()
            for d in enum["stop_day"]]
        return enum

    @staticmethod
    def _hand_over(e: np.ndarray, day: np.ndarray, enum: pd.DataFrame) -> np.ndarray:
        """Interviews an enumerator would have done after stopping go to a teammate."""
        e = e.copy()
        for k, stop in enum["stop_day"].dropna().items():
            team = enum.index[(enum["region"] == enum.at[k, "region"]) & enum["stop_day"].isna()]
            after = [t for t in team if t > k] or list(team)
            e[(e == k) & (day >= int(stop))] = after[0]
        return e

    def _build_clean_records(self, n: int, enum: pd.DataFrame) -> pd.DataFrame:
        rng = self._rng
        e = rng.integers(len(enum), size=n)
        day = rng.integers(schema.FIELDWORK_DAYS, size=n)
        e = self._hand_over(e, day, enum)
        region = enum["region"].to_numpy()[e]
        district = enum["district"].to_numpy()[e]

        centres = {d: c for dists in schema.REGIONS.values() for d, c in dists.items()}
        lat = np.array([centres[d][0] for d in district])
        lon = np.array([centres[d][1] for d in district])
        jitter = schema.GPS_JITTER
        start_min = rng.integers(8 * 60, 17 * 60, size=n)
        start = (pd.Timestamp(schema.FIELDWORK_START)
                 + pd.to_timedelta(day, unit="D") + pd.to_timedelta(start_min, unit="min"))
        duration = np.clip(rng.normal(45, 12, n), *schema.CLEAN_DURATION_MIN).round()

        age = np.floor(rng.triangular(schema.CLEAN_AGE[0], 30, schema.CLEAN_AGE[1] + 1, n))
        hh_size = np.clip(rng.poisson(4, n) + 1, *schema.CLEAN_HH_SIZE)
        children = np.floor(rng.random(n) * (np.minimum(3, hh_size - 1) + 1))

        owns_land = rng.random(n) < 0.65
        land = np.clip(rng.lognormal(np.log(2), 0.7, n), *schema.CLEAN_LAND_ACRES).round(1)
        livestock = rng.random(n) < 0.5
        cattle = np.clip(rng.poisson(4, n), *schema.CLEAN_CATTLE)

        median = schema.BASE_MONTHLY_INCOME * np.array(
            [schema.REGION_INCOME_FACTOR[r] for r in region])
        lo, hi = np.log(schema.INCOME_CLIP[0]), np.log(schema.INCOME_CLIP[1])
        income = (median * np.exp(np.clip(rng.normal(0, schema.INCOME_SIGMA, n), lo, hi))).round(-3)

        def pick(options, p):
            return np.array(options, dtype=object)[rng.choice(len(options), size=n, p=p)]

        df = pd.DataFrame({
            "region": region,
            "district": district,
            "enumerator_id": enum["enumerator_id"].to_numpy()[e],
            "start_time": start,
            "end_time": start + pd.to_timedelta(duration, unit="min"),
            "gps_lat": (lat + rng.uniform(-jitter, jitter, n)).round(5),
            "gps_lon": (lon + rng.uniform(-jitter, jitter, n)).round(5),
            "resp_age": age.astype(int),
            "resp_sex": pick(schema.SEX, [0.55, 0.45]),
            "marital_status": pick(schema.MARITAL_STATUS, [0.30, 0.50, 0.10, 0.10]),
            "hh_size": hh_size.astype(int),
            "children_under5": children.astype(int),
            "owns_land": np.where(owns_land, "Yes", "No"),
            "land_acres": np.where(owns_land, land, np.nan),
            "has_livestock": np.where(livestock, "Yes", "No"),
            "num_cattle": np.where(livestock, cattle, np.nan),
            "monthly_income_ugx": income,
            "main_water_source": pick(schema.WATER_SOURCE, [0.15, 0.35, 0.15, 0.15, 0.10, 0.10]),
            "toilet_type": pick(schema.TOILET_TYPE, [0.05, 0.20, 0.65, 0.10]),
            "roof_material": pick(schema.ROOF_MATERIAL, [0.75, 0.05, 0.15, 0.05]),
        })
        df = df.sort_values("start_time", ignore_index=True)
        df.insert(0, "record_id", [f"SUB-{i + 1:05d}" for i in range(n)])
        df.insert(1, "instance_uuid", [f"uuid:{self._faker.uuid4()}" for _ in range(n)])
        seq = df.groupby("district").cumcount() + 1
        df.insert(2, "hh_id", "HH-" + df["district"].map(schema.DISTRICT_CODES)
                  + "-" + seq.map("{:04d}".format))

        for col in ["resp_age", "hh_size", "children_under5", "num_cattle", "monthly_income_ugx"]:
            df[col] = df[col].astype("Int64")
        return df

    def _inject_errors(self, df: pd.DataFrame, enum: pd.DataFrame) -> list[PlantedError]:
        cfg, rng = self._config, self._rng
        rate = df["enumerator_id"].map(enum.set_index("enumerator_id")["error_rate"]).to_numpy()
        targets = np.flatnonzero(rng.random(len(df)) < rate)

        cats = list(cfg.category_weights)
        weights = np.array([cfg.category_weights[c] for c in cats])
        chosen = rng.choice(cats, size=len(targets), p=weights / weights.sum())
        injectors = {c: INJECTORS[c](rng) for c in cats}
        return [injectors[c].inject(df, int(i)) for i, c in zip(targets, chosen)]

    def _add_duplicates(self, df, enum, planted, n_dup):
        """Re-submit ``n_dup`` clean records under new IDs, weighted towards weak enumerators."""
        if n_dup == 0:
            return df, []
        dirty = {e.record_id for e in planted}
        pool = df[~df["record_id"].isin(dirty)]
        rate = pool["enumerator_id"].map(enum.set_index("enumerator_id")["error_rate"]).to_numpy()
        picks = self._rng.choice(len(pool), size=n_dup, replace=False, p=rate / rate.sum())

        dups = pool.iloc[picks].copy()
        originals = dups["record_id"].tolist()
        start = len(df) + 1
        dups["record_id"] = [f"SUB-{start + i:05d}" for i in range(n_dup)]
        dups["instance_uuid"] = [f"uuid:{self._faker.uuid4()}" for _ in range(n_dup)]
        errors = [PlantedError(new, "duplicate", "hh_id", f"Duplicate submission of {orig}", orig)
                  for new, orig in zip(dups["record_id"], originals)]
        return pd.concat([df, dups], ignore_index=True), errors

    def _add_upload_times(self, df: pd.DataFrame, enum: pd.DataFrame,
                          planted: list[PlantedError]) -> list[PlantedError]:
        """Add ``submitted_at`` (time received on the server) and plant late uploads.

        Clean records sync within a day of the interview. A duplicate is a re-send, so it
        arrives a few hours after its original. Late uploads are planted only on records
        that have no other planted error and that no duplicate copies.
        """
        cfg, rng = self._config, self._rng2
        finished = df[["start_time", "end_time"]].max(axis=1)
        hours = np.clip(rng.exponential(4, len(df)), *schema.CLEAN_UPLOAD_HOURS)
        submitted = (finished + pd.to_timedelta(hours, unit="h")).dt.floor("min")

        by_id = pd.Series(submitted.to_numpy(), index=df["record_id"])
        dups = {p.record_id: p.duplicate_of for p in planted if p.category == "duplicate"}
        dup_rows = df["record_id"].isin(dups)
        if dup_rows.any():
            resend = pd.to_timedelta(rng.uniform(1, 24, int(dup_rows.sum())), unit="h")
            originals = by_id.loc[df.loc[dup_rows, "record_id"].map(dups)].to_numpy()
            submitted[dup_rows] = pd.Series(originals + resend.to_numpy()).dt.floor("min").to_numpy()

        taken = {p.record_id for p in planted} | set(dups.values())
        pool = df.index[~df["record_id"].isin(taken)]
        n_late = int(round(len(df) * cfg.late_upload_rate))
        errors: list[PlantedError] = []
        if n_late:
            rate = df.loc[pool, "enumerator_id"].map(enum.set_index("enumerator_id")["error_rate"])
            picks = rng.choice(pool, size=n_late, replace=False, p=(rate / rate.sum()).to_numpy())
            days = rng.uniform(*schema.LATE_UPLOAD_DAYS, n_late)
            submitted[picks] = (finished[picks] + pd.to_timedelta(days, unit="D")).dt.floor("min")
            errors = [PlantedError(df.at[i, "record_id"], "timeliness", "submitted_at",
                                   f"Uploaded {d:.1f} days after the interview")
                      for i, d in zip(picks, days)]
        df["submitted_at"] = submitted
        return errors
