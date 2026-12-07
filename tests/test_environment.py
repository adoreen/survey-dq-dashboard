"""Smoke tests: confirm the environment can read every planned input format."""

import pandas as pd

from dq_dashboard.exceptions import InvalidFileError, RuleConfigError


def _sample() -> pd.DataFrame:
    return pd.DataFrame({"hh_id": [1, 2], "age": [34, 51], "region": ["Central", "Northern"]})


def test_csv_excel_json_stata_roundtrip(tmp_path):
    df = _sample()
    df.to_csv(tmp_path / "s.csv", index=False)
    df.to_excel(tmp_path / "s.xlsx", index=False)
    df.to_json(tmp_path / "s.json", orient="records")
    df.to_stata(tmp_path / "s.dta", write_index=False)

    assert pd.read_csv(tmp_path / "s.csv").shape == (2, 3)
    assert pd.read_excel(tmp_path / "s.xlsx", engine="calamine").shape == (2, 3)
    assert pd.read_json(tmp_path / "s.json").shape == (2, 3)
    assert pd.read_stata(tmp_path / "s.dta").shape == (2, 3)


def test_pyreadstat_reads_stata(tmp_path):
    import pyreadstat

    _sample().to_stata(tmp_path / "s.dta", write_index=False)
    df, meta = pyreadstat.read_dta(str(tmp_path / "s.dta"))
    assert list(df.columns) == ["hh_id", "age", "region"]
    assert meta.number_rows == 2


def test_dashboard_libraries_import():
    import plotly  # noqa: F401
    import streamlit  # noqa: F401
    import yaml  # noqa: F401
    from faker import Faker  # noqa: F401


def test_custom_exceptions_share_base():
    assert issubclass(InvalidFileError, Exception)
    assert issubclass(RuleConfigError, Exception)
