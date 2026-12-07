"""Shared fixtures: one small synthetic dataset exported in every format."""

import pytest

from dq_dashboard.synthetic import GeneratorConfig, SurveyExporter, SyntheticSurveyGenerator


@pytest.fixture(scope="session")
def small_survey():
    return SyntheticSurveyGenerator(GeneratorConfig(n_records=600, seed=11)).generate()


@pytest.fixture(scope="session")
def survey_files(small_survey, tmp_path_factory):
    """{'csv': Path, 'xlsx': Path, 'json': Path, 'dta': Path, ...}"""
    return SurveyExporter(tmp_path_factory.mktemp("exports")).export(small_survey)
