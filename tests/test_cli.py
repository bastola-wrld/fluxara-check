"""Tests for the command line."""
import pathlib

import pytest

from fluxara_check.cli import main

EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "examples" / "sites.csv"
HEADER = "site_id,latitude,longitude,start,end\n"


def test_sites_prints_one_line_for_each_site(tmp_path, capsys):
    path = tmp_path / "sites.csv"
    path.write_text(HEADER + "a,32.0,-102.0,2026-07-01,2026-09-30\n", encoding="utf-8")
    assert main(["sites", str(path)]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].split() == [
        "site_id", "latitude", "longitude", "start", "end", "days", "EMIT", "record", "why",
    ]
    assert lines[1].split(maxsplit=6) == [
        "a", "32.0000", "-102.0000", "2026-07-01", "2026-09-30", "92",
        "part (62 of 92 days)  the record ends on 2026-08-31",
    ]
    assert f"1 sites read from {path}" in out
    assert "never means that there was no leak" in out


def test_the_example_list_in_the_repository_works(capsys):
    assert main(["sites", str(EXAMPLE)]) == 0
    out = capsys.readouterr().out
    for answer in ("whole (", "part (", "none ("):
        assert answer in out


def test_a_list_with_problems_is_refused_with_every_problem(tmp_path, capsys):
    path = tmp_path / "sites.csv"
    path.write_text(HEADER + "a,95,-102.0,2026-07-01,soon\n", encoding="utf-8")
    assert main(["sites", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        f"{path} has 2 problem(s):",
        "  Line 2: latitude '95' must be a number from -90 to 90",
        "  Line 2: end 'soon' must be a day written as YYYY-MM-DD",
    ]


def test_a_missing_file_is_reported(tmp_path, capsys):
    path = tmp_path / "nothing.csv"
    assert main(["sites", str(path)]) == 2
    assert capsys.readouterr().err == f"No such file: {path}\n"


def test_a_file_that_is_not_utf8_gets_a_helpful_message(tmp_path, capsys):
    path = tmp_path / "sites.csv"
    path.write_bytes((HEADER + "caf\xe9,32.0,-102.0,2026-07-01,2026-09-30\n").encode("latin-1"))
    assert main(["sites", str(path)]) == 2
    assert "save it as CSV UTF-8" in capsys.readouterr().err


def test_version(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out == "fluxara-check 0.1.0\n"
