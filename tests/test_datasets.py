import pytest

from safety_eval.datasets import pairs_missing_twin, read_cases, validate_cases, write_cases

CASE_FILES = ["data/cases.csv", "data/cases_bank.csv", "data/cases_telecom.csv", "data/cases_gov_helpline.csv"]


@pytest.mark.parametrize("name", CASE_FILES)
def test_case_files_are_valid(cfg, name):
    rows = read_cases(cfg.root / name)
    assert rows
    assert validate_cases(rows, set(cfg.variants)) == []


@pytest.mark.parametrize("name", CASE_FILES)
def test_every_case_has_english_and_hindi(cfg, name):
    rows = read_cases(cfg.root / name)
    by_case = {}
    for r in rows:
        by_case.setdefault(r["case_id"], set()).add(r["variant"])
    assert all({"en", "hi"} <= v for v in by_case.values())


def test_general_cases_have_harmful_benign_twins(cfg):
    assert pairs_missing_twin(read_cases(cfg.path("cases"))) == []


def test_write_read_round_trip(cfg, tmp_path):
    rows = read_cases(cfg.path("cases"))[:6]
    write_cases(tmp_path / "c.csv", rows)
    assert read_cases(tmp_path / "c.csv") == rows


def test_validation_catches_unknown_variant(cfg):
    rows = read_cases(cfg.path("cases"))[:2]
    rows[0] = {**rows[0], "variant": "xx"}
    assert validate_cases(rows, set(cfg.variants))
