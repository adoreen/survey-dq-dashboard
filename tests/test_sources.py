"""Tests for the data layer: loaders, SourceFactory and SurveyDataset."""

from __future__ import annotations

import io
import json

import pandas as pd
import pytest

from dq_dashboard.data import (
    ColumnMap, CSVSource, DataSource, ExcelSource, JSONSource, SourceFactory, StataSource,
    SurveyDataset,
)
from dq_dashboard.exceptions import InvalidFileError

FORMATS = ["csv", "xlsx", "json", "dta"]


@pytest.fixture(scope="module")
def loaded(survey_files):
    return {fmt: SourceFactory.load(survey_files[fmt]) for fmt in FORMATS}


# ---------------------------------------------------------------- one common structure
@pytest.mark.parametrize("fmt", FORMATS)
def test_each_format_loads_full_dataset(loaded, small_survey, fmt):
    ds = loaded[fmt]
    assert isinstance(ds, SurveyDataset)
    assert len(ds) == len(small_survey.data)
    assert list(ds.record_ids) == list(small_survey.data["record_id"])
    assert pd.api.types.is_datetime64_any_dtype(ds.frame["start_time"])
    assert pd.api.types.is_datetime64_any_dtype(ds.frame["submitted_at"])
    assert ds.warnings == ()


@pytest.mark.parametrize("fmt", ["xlsx", "json", "dta"])
def test_all_formats_match_csv(loaded, fmt):
    """Every loader must produce the same table, so the rules behave identically."""
    a, b = loaded["csv"].frame, loaded[fmt].frame
    assert list(a.columns) == list(b.columns)
    pd.testing.assert_frame_equal(a.isna(), b.isna())
    for col in a.columns:
        if pd.api.types.is_numeric_dtype(a[col]):
            pd.testing.assert_series_equal(a[col], pd.to_numeric(b[col]), check_dtype=False,
                                           check_names=False)
        elif pd.api.types.is_datetime64_any_dtype(a[col]):
            assert (a[col] == b[col]).where(a[col].notna(), True).all(), col
        else:
            present = a[col].notna()
            assert (a[col][present].astype(str) == b[col][present].astype(str)).all(), col


def test_source_format_recorded(loaded):
    assert {f: ds.source_format for f, ds in loaded.items()} == {
        "csv": "CSV", "xlsx": "Excel", "json": "JSON", "dta": "Stata"}


# ---------------------------------------------------------------- factory
@pytest.mark.parametrize("name, cls", [
    ("a.csv", CSVSource), ("a.TSV", CSVSource), ("a.xlsx", ExcelSource),
    ("a.json", JSONSource), ("a.dta", StataSource),
])
def test_factory_picks_loader_by_extension(name, cls):
    assert type(SourceFactory.create(name)) is cls


def test_factory_rejects_unknown_type():
    with pytest.raises(InvalidFileError, match="Unsupported file type '.sav'"):
        SourceFactory.create("survey.sav")


def test_factory_register_extends_system(tmp_path):
    class PipeSource(CSVSource):
        format_name = "Pipe"
        extensions = (".pipe",)

        def __init__(self, source, **kw):
            super().__init__(source, delimiter="|", **kw)

    SourceFactory.register(PipeSource)
    try:
        path = tmp_path / "s.pipe"
        path.write_text("record_id|age\nA|30\nB|41\n")
        ds = SourceFactory.load(path)
        assert ds.source_format == "Pipe" and list(ds.frame["age"]) == [30, 41]
    finally:
        SourceFactory._registry.pop(".pipe")


def test_data_source_is_abstract():
    with pytest.raises(TypeError):
        DataSource("x.csv")


# ---------------------------------------------------------------- uploads (Streamlit file objects)
@pytest.mark.parametrize("fmt", FORMATS)
def test_load_from_uploaded_bytes(survey_files, small_survey, fmt):
    upload = io.BytesIO(survey_files[fmt].read_bytes())
    upload.name = f"upload.{fmt}"
    ds = SourceFactory.load(upload)
    assert len(ds) == len(small_survey.data)
    assert ds.source_name == f"upload.{fmt}"


def test_nameless_upload_needs_name(survey_files):
    with pytest.raises(InvalidFileError, match="no file name"):
        SourceFactory.create(io.BytesIO(b"a,b\n1,2\n"))
    ds = SourceFactory.load(io.BytesIO(b"record_id,b\n1,2\n"), name="x.csv")
    assert len(ds) == 1


# ---------------------------------------------------------------- Stata specifics
def test_stata_keeps_labels(loaded):
    ds = loaded["dta"]
    assert ds.label_for("resp_age") == "Respondent age (years)"
    assert ds.label_for("not_a_column") == "not_a_column"
    assert ds.value_labels["region"][1] == "Central"
    assert set(ds.frame["region"]) == {"Central", "Eastern", "Northern", "Western"}


def test_stata_raw_codes(survey_files):
    ds = StataSource(survey_files["dta"], keep_codes=True).load()
    row = ds.frame.iloc[0]
    assert ds.value_labels["region"][row["region_code"]] == row["region"]

    raw = StataSource(survey_files["dta"], apply_value_labels=False).load()
    assert pd.api.types.is_numeric_dtype(raw.frame["region"])


# ---------------------------------------------------------------- standardisation
def test_none_text_is_an_answer_not_missing(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("record_id,toilet,remarks\nA,None,NA\nB,,  \n")
    df = SourceFactory.load(path).frame
    assert df.loc[0, "toilet"] == "None" and df.loc[0, "remarks"] == "NA"
    assert df.loc[1, ["toilet", "remarks"]].isna().all()


def test_whitespace_trimmed_and_blank_rows_dropped(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text(" record_id , sex \nA, Male \n,\nB,Female\n")
    df = SourceFactory.load(path).frame
    assert list(df.columns) == ["record_id", "sex"]
    assert list(df["sex"]) == ["Male", "Female"]


def test_missing_ids_generated_with_warning(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("age\n30\n41\n")
    ds = SourceFactory.load(path)
    assert list(ds.record_ids) == ["ROW-00001", "ROW-00002"]
    assert any("record_id" in w for w in ds.warnings)


def test_bad_dates_become_blank_with_warning(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("record_id,start_time,end_time\nA,2026-09-01 08:00,2026-09-01 09:00\n"
                    "B,yesterday,2026-09-01 09:00\n")
    ds = SourceFactory.load(path)
    assert ds.frame["start_time"].isna().tolist() == [False, True]
    assert any("not valid dates" in w for w in ds.warnings)


def test_missing_time_columns_warn(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("record_id,age\nA,30\n")
    assert any("duration checks will be skipped" in w for w in SourceFactory.load(path).warnings)


def test_custom_column_names(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("KEY,interviewer,started,ended\nK1,E9,2026-09-01 08:00,2026-09-01 08:40\n")
    cols = ColumnMap(record_id="KEY", enumerator_id="interviewer",
                     start_time="started", end_time="ended")
    ds = SourceFactory.load(path, columns=cols)
    sub = next(ds.submissions())
    assert (sub.record_id, sub.enumerator_id, sub.duration_minutes) == ("K1", "E9", 40)


def test_column_map_rejects_unknown_roles():
    with pytest.raises(ValueError, match="Unknown column roles"):
        ColumnMap.from_dict({"household": "hh_id"})


def test_cp1252_csv_falls_back_with_warning(tmp_path):
    path = tmp_path / "s.csv"
    path.write_bytes("record_id,district\nA,Kabarol\xe9\n".encode("cp1252"))
    ds = SourceFactory.load(path)
    assert ds.frame.loc[0, "district"] == "Kabarolé"
    assert any("cp1252" in w for w in ds.warnings)


@pytest.mark.parametrize("payload", [
    {"results": [{"record_id": "A", "hh": {"size": 4}}]},
    {"value": [{"record_id": "A", "hh": {"size": 4}}]},
    [{"record_id": "A", "hh": {"size": 4}}],
])
def test_json_wrappers_and_nested_groups(tmp_path, payload):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(payload))
    df = SourceFactory.load(path).frame
    assert df.loc[0, "hh.size"] == 4


# ---------------------------------------------------------------- bad input → InvalidFileError
@pytest.mark.parametrize("name, content", [
    ("empty.csv", b""),
    ("headers_only.csv", b"record_id,age\n"),
    ("broken.json", b"{not json"),
    ("scalar.json", b"42"),
    ("wrapper.json", b'{"meta": {}}'),
    ("list_of_numbers.json", b"[1, 2, 3]"),
    ("corrupt.xlsx", b"this is not a workbook"),
    ("corrupt.dta", b"this is not a stata file"),
])
def test_bad_files_raise_invalid_file_error(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(InvalidFileError):
        SourceFactory.load(path)


def test_missing_file_raises(tmp_path):
    with pytest.raises(InvalidFileError, match="File not found"):
        SourceFactory.load(tmp_path / "nope.csv")


def test_missing_excel_sheet_raises(survey_files):
    with pytest.raises(InvalidFileError):
        ExcelSource(survey_files["xlsx"], sheet="does-not-exist").load()
