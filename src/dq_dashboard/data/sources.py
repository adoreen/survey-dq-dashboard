"""Loaders that turn survey exports into a :class:`SurveyDataset`.

``DataSource.load()`` is a template method. It checks the input, calls the subclass's
``_read()`` for the format-specific part, then applies the same standardisation to
every format. Each subclass therefore only has to know how to read its own file type.
"""

from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import IO, Any

import numpy as np
import pandas as pd

from ..exceptions import InvalidFileError
from .dataset import ColumnMap, SurveyDataset

Metadata = dict[str, Any]
# Only genuinely empty cells count as missing. Text such as "None" or "NA" stays as
# an answer, so a valid option is never silently turned into a missing value.
NA_VALUES = [""]


class DataSource(ABC):
    """Abstract survey loader. Accepts a file path or an uploaded file-like object."""

    format_name: str = ""
    extensions: tuple[str, ...] = ()

    def __init__(self, source: str | Path | IO[bytes], *, name: str | None = None,
                 columns: ColumnMap | None = None,
                 datetime_columns: list[str] | None = None) -> None:
        if isinstance(source, (str, Path)):
            self._path: Path | None = Path(source)
            self._buffer: IO[bytes] | None = None
            self._name = name or self._path.name
        elif hasattr(source, "read"):
            self._path = None
            self._buffer = source
            self._name = name or getattr(source, "name", "upload")
        else:
            raise InvalidFileError(f"Expected a file path or file object, got {type(source).__name__}")
        self._columns = columns or ColumnMap()
        self._datetime_columns = (list(datetime_columns) if datetime_columns is not None
                                  else [self._columns.start_time, self._columns.end_time])

    @property
    def name(self) -> str:
        return self._name

    # ------------------------------------------------------------------ template method
    def load(self) -> SurveyDataset:
        """Read, standardise and wrap the data. Raises InvalidFileError on bad input."""
        if self._path is not None and not self._path.is_file():
            raise InvalidFileError(f"File not found: {self._path}")
        try:
            frame, meta = self._read()
        except InvalidFileError:
            raise
        except Exception as exc:  # library errors differ per format, so report them uniformly
            raise InvalidFileError(
                f"Could not read '{self._name}' as {self.format_name}: {exc}") from exc

        warnings: list[str] = list(meta.get("warnings", []))
        frame = self._standardise(frame, warnings)
        return SurveyDataset(
            frame, source_name=self._name, source_format=self.format_name,
            columns=self._columns, variable_labels=meta.get("variable_labels"),
            value_labels=meta.get("value_labels"), warnings=warnings,
        )

    @abstractmethod
    def _read(self) -> tuple[pd.DataFrame, Metadata]:
        """Return the raw table and any metadata (variable/value labels, warnings)."""

    # ------------------------------------------------------------------ shared steps
    def _input(self) -> Path | IO[bytes]:
        """The path, or the buffer rewound to the start (so it can be re-read)."""
        if self._buffer is not None:
            self._buffer.seek(0)
            return self._buffer
        return self._path

    def _read_bytes(self) -> bytes:
        if self._buffer is not None:
            self._buffer.seek(0)
            return self._buffer.read()
        return self._path.read_bytes()

    def _standardise(self, frame: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
        frame.columns = [str(c).strip() for c in frame.columns]

        for col in frame.columns:
            if frame[col].dtype == object or pd.api.types.is_string_dtype(frame[col]):
                frame[col] = frame[col].map(lambda v: v.strip() if isinstance(v, str) else v)
                frame[col] = frame[col].replace("", np.nan)

        frame = frame.dropna(how="all").reset_index(drop=True)
        if frame.empty or frame.shape[1] == 0:
            raise InvalidFileError(f"'{self._name}' contains no survey records")

        id_col = self._columns.record_id
        if id_col not in frame.columns:
            frame.insert(0, id_col, [f"ROW-{i + 1:05d}" for i in range(len(frame))])
            warnings.append(f"No '{id_col}' column; generated row IDs ROW-00001…")
        else:
            blank = frame[id_col].isna()
            if blank.any():
                frame.loc[blank, id_col] = [f"ROW-{i + 1:05d}" for i in np.flatnonzero(blank)]
                warnings.append(f"{int(blank.sum())} records had no {id_col}; generated row IDs")
            frame[id_col] = frame[id_col].astype(str)

        optional = [c for c in (self._columns.submitted_at,)
                    if c in frame.columns and c not in self._datetime_columns]
        for col in [*self._datetime_columns, *optional]:
            if col not in frame.columns:
                warnings.append(f"Column '{col}' not found; interview duration checks will be skipped")
                continue
            if pd.api.types.is_datetime64_any_dtype(frame[col]):
                continue
            parsed = pd.to_datetime(frame[col], errors="coerce", format="mixed")
            bad = int((parsed.isna() & frame[col].notna()).sum())
            if bad:
                warnings.append(f"{bad} value(s) in '{col}' are not valid dates and were treated as blank")
            frame[col] = parsed
        return frame


class CSVSource(DataSource):
    """Comma- or tab-separated text. Tries UTF-8 first, then Windows-1252."""

    format_name = "CSV"
    extensions = (".csv", ".tsv", ".txt")

    def __init__(self, source, *, delimiter: str | None = None, encoding: str | None = None,
                 **kwargs) -> None:
        super().__init__(source, **kwargs)
        self._delimiter = delimiter or ("\t" if self._name.lower().endswith(".tsv") else ",")
        self._encodings = [encoding] if encoding else ["utf-8-sig", "cp1252"]

    def _read(self):
        last_error: Exception | None = None
        for enc in self._encodings:
            try:
                frame = pd.read_csv(self._input(), sep=self._delimiter, encoding=enc,
                                    keep_default_na=False, na_values=NA_VALUES)
                meta = {} if enc == self._encodings[0] else {
                    "warnings": [f"File is not UTF-8; read using {enc} encoding"]}
                return frame, meta
            except UnicodeDecodeError as exc:
                last_error = exc
        raise InvalidFileError(f"Could not decode '{self._name}': {last_error}")


class ExcelSource(DataSource):
    """Excel workbook (.xlsx / .xlsm). Reads the first sheet unless one is named."""

    format_name = "Excel"
    extensions = (".xlsx", ".xlsm")

    def __init__(self, source, *, sheet: str | int = 0, **kwargs) -> None:
        super().__init__(source, **kwargs)
        self._sheet = sheet

    def _read(self):
        frame = pd.read_excel(self._input(), sheet_name=self._sheet, engine=self._engine(),
                              keep_default_na=False, na_values=NA_VALUES)
        return frame, {}

    @staticmethod
    def _engine() -> str:
        """calamine is about 6x faster than openpyxl; fall back if it is not installed."""
        try:
            import python_calamine  # noqa: F401
            return "calamine"
        except ImportError:  # pragma: no cover
            return "openpyxl"


class JSONSource(DataSource):
    """JSON list of records, or an object wrapping one (Kobo ``results``, OData ``value``…).

    Nested groups are flattened with dots, for example ``household.hh_size``.
    """

    format_name = "JSON"
    extensions = (".json",)
    WRAPPER_KEYS = ("results", "data", "records", "submissions", "value")

    def _read(self):
        try:
            payload = json.loads(self._read_bytes().decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InvalidFileError(f"'{self._name}' is not valid JSON: {exc}") from exc

        records = payload
        if isinstance(payload, dict):
            key = next((k for k in self.WRAPPER_KEYS if isinstance(payload.get(k), list)), None)
            if key is None:
                raise InvalidFileError(
                    f"'{self._name}': expected a list of records or an object with one of "
                    f"{list(self.WRAPPER_KEYS)}")
            records = payload[key]
        if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
            raise InvalidFileError(f"'{self._name}': expected a list of JSON objects (one per record)")
        return pd.json_normalize(records, sep="."), {}


class StataSource(DataSource):
    """Stata .dta file, keeping variable labels and (optionally) applying value labels.

    Extended missing values (``.a`` to ``.z``) are read as blank, so they count as
    missing answers. With ``keep_codes=True`` the original numeric code of each labelled
    variable is kept in an extra ``<column>_code`` column.
    """

    format_name = "Stata"
    extensions = (".dta",)

    def __init__(self, source, *, apply_value_labels: bool = True, keep_codes: bool = False,
                 **kwargs) -> None:
        super().__init__(source, **kwargs)
        self._apply_value_labels = apply_value_labels
        self._keep_codes = keep_codes

    def _read(self):
        try:
            import pyreadstat
        except ImportError:  # pragma: no cover - pyreadstat is in requirements.txt
            return self._read_with_pandas()

        path, temp = self._as_path()
        try:
            frame, meta = pyreadstat.read_dta(str(path))
        finally:
            if temp:
                os.unlink(path)

        value_labels = {col: meta.value_labels[labelset]
                        for col, labelset in meta.variable_to_label.items()
                        if labelset in meta.value_labels}
        if self._apply_value_labels:
            for col, labels in value_labels.items():
                codes = frame[col]
                if self._keep_codes:
                    frame[f"{col}_code"] = codes
                mapped = codes.map(labels).astype(object)
                frame[col] = mapped.where(mapped.notna(), codes.astype(object))
        return frame, {"variable_labels": meta.column_names_to_labels,
                       "value_labels": value_labels}

    def _read_with_pandas(self):
        with pd.read_stata(self._input(), iterator=True,
                           convert_categoricals=self._apply_value_labels) as reader:
            frame = reader.read()
            return frame, {"variable_labels": reader.variable_labels(),
                           "value_labels": reader.value_labels()}

    def _as_path(self) -> tuple[Path, bool]:
        """pyreadstat needs a real file, so uploads are written to a temporary one."""
        if self._path is not None:
            return self._path, False
        with tempfile.NamedTemporaryFile(suffix=".dta", delete=False) as tmp:
            tmp.write(self._read_bytes())
        return Path(tmp.name), True
