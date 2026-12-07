"""Write a generated survey to CSV, Excel, JSON and Stata, plus its ground-truth files."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import schema
from .generator import GeneratedSurvey

SUPPORTED_FORMATS = ("csv", "xlsx", "json", "dta")
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATETIME_COLUMNS = ("start_time", "end_time", "submitted_at")


class SurveyExporter:
    """Saves a :class:`GeneratedSurvey` in every input format the dashboard accepts."""

    def __init__(self, out_dir: str | Path, basename: str = "household_survey") -> None:
        self._out_dir = Path(out_dir)
        self._basename = basename

    def export(self, survey: GeneratedSurvey,
               formats: tuple[str, ...] = SUPPORTED_FORMATS) -> dict[str, Path]:
        """Write the data in each format, plus ``answer_key.csv`` and ``enumerators.csv``.

        ``enumerators.csv`` is the roster with each enumerator's assigned workload
        (``target``). The dashboard reads it to measure field progress.
        """
        unknown = set(formats) - set(SUPPORTED_FORMATS)
        if unknown:
            raise ValueError(f"Unsupported format(s): {sorted(unknown)}")
        self._out_dir.mkdir(parents=True, exist_ok=True)

        written = {}
        for fmt in formats:
            path = self._out_dir / f"{self._basename}.{fmt}"
            getattr(self, f"_write_{fmt}")(survey.data, path)
            written[fmt] = path

        written["answer_key"] = self._out_dir / "answer_key.csv"
        survey.answer_key.to_csv(written["answer_key"], index=False)
        written["enumerators"] = self._out_dir / "enumerators.csv"
        survey.enumerators.to_csv(written["enumerators"], index=False)
        return written

    # ------------------------------------------------------------------ writers
    @staticmethod
    def _write_csv(df: pd.DataFrame, path: Path) -> None:
        df.to_csv(path, index=False, date_format=DATETIME_FORMAT)

    @staticmethod
    def _write_xlsx(df: pd.DataFrame, path: Path) -> None:
        df.to_excel(path, index=False, sheet_name="survey")

    @staticmethod
    def _write_json(df: pd.DataFrame, path: Path) -> None:
        out = df.copy()
        for col in DATETIME_COLUMNS:
            out[col] = out[col].dt.strftime(DATETIME_FORMAT)
        out.to_json(path, orient="records", indent=1)

    @staticmethod
    def _write_dta(df: pd.DataFrame, path: Path) -> None:
        """Stata export with variable labels and categorical columns as labelled integers.

        Labels are 1-based codes (for example region 1 = "Central"). Blank categorical
        answers become Stata missing (``.``).
        """
        import pyreadstat

        out = df.copy()
        value_labels = {}
        for col, options in schema.LABELLED_COLUMNS.items():
            codes = {label: i + 1 for i, label in enumerate(options)}
            out[col] = out[col].map(codes).astype("float64")
            value_labels[col] = {i + 1: label for i, label in enumerate(options)}

        for col in out.columns:
            if isinstance(out[col].dtype, pd.Int64Dtype):
                out[col] = out[col].astype("float64")
            elif pd.api.types.is_datetime64_any_dtype(out[col]):
                out[col] = out[col].astype("datetime64[ns]")
            elif not pd.api.types.is_numeric_dtype(out[col]):
                out[col] = out[col].astype(object).where(out[col].notna(), "")

        pyreadstat.write_dta(
            out, str(path),
            file_label="Synthetic household survey (planted errors)",
            column_labels=[schema.VARIABLE_LABELS[c] for c in out.columns],
            variable_value_labels=value_labels,
            version=15,
        )


def load_survey_frame(path: str | Path) -> pd.DataFrame:
    """Read any exported file back into the canonical frame (used by tests only).

    The real loaders arrive in Week 1 as ``DataSource`` subclasses. This helper only
    proves that the exports round-trip.
    """
    path = Path(path)
    suffix = path.suffix.lower().lstrip(".")
    if suffix == "csv":
        df = pd.read_csv(path, parse_dates=list(DATETIME_COLUMNS))
    elif suffix == "xlsx":
        df = pd.read_excel(path, engine="calamine")
    elif suffix == "json":
        df = pd.read_json(path, orient="records")
        for col in DATETIME_COLUMNS:
            df[col] = pd.to_datetime(df[col])
    elif suffix == "dta":
        import pyreadstat
        df, _ = pyreadstat.read_dta(str(path), apply_value_formats=True)
        df = df.replace("", np.nan)
    else:
        raise ValueError(f"Unsupported file: {path}")
    return df
