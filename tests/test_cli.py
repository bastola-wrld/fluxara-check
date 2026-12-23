"""Tests for the command line."""
import hashlib
import json
import pathlib
import re
from datetime import UTC, datetime

import pytest
import requests
from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check.cli import main

EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "examples" / "sites.csv"
HEADER = "site_id,latitude,longitude,start,end\n"
STARTED = datetime(2026, 12, 23, 13, 5, 1, tzinfo=UTC)
FINISHED = datetime(2026, 12, 23, 13, 5, 9, tzinfo=UTC)
THREE_SITES = HEADER + (
    "texas,32.2412,-102.0489,2025-09-01,2025-09-30\n"     # on a plume NASA reports
    "empty,10.0,10.0,2025-09-01,2025-09-30\n"             # NASA reports nothing here
    "late,31.8,6.0,2026-10-01,2026-12-31\n"               # after the end of the record
)


def save(tmp_path, text):
    path = tmp_path / "sites.csv"
    path.write_text(text, encoding="utf-8")
    return path


def clock(*moments):
    """A clock for tests: each call gives the next moment."""
    waiting = list(moments)
    return lambda: waiting.pop(0)


def cells(line):
    """Split one printed line into its columns."""
    return re.split(r"\s{2,}", line.strip())


# fluxara-check sites

def test_sites_prints_one_line_for_each_site(tmp_path, capsys):
    path = save(tmp_path, HEADER + "a,32.0,-102.0,2026-07-01,2026-09-30\n")
    assert main(["sites", str(path)]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert cells(lines[0]) == [
        "site_id", "latitude", "longitude", "start", "end", "days", "EMIT record", "why",
    ]
    assert cells(lines[1]) == [
        "a", "32.0000", "-102.0000", "2026-07-01", "2026-09-30", "92",
        "part (62 of 92 days)", "the record ends on 2026-08-31",
    ]
    assert f"1 sites read from {path}" in out
    assert "never means that there was no leak" in out


def test_the_example_list_in_the_repository_works(capsys):
    assert main(["sites", str(EXAMPLE)]) == 0
    out = capsys.readouterr().out
    for answer in ("whole (", "part (", "none ("):
        assert answer in out


def test_a_list_with_problems_is_refused_with_every_problem(tmp_path, capsys):
    path = save(tmp_path, HEADER + "a,95,-102.0,2026-07-01,soon\n")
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


# fluxara-check emit

def run_three_sites(tmp_path):
    path = save(tmp_path, THREE_SITES)
    http = FakeHTTP([
        FakeResponse(load_fixture("emit_cmr_granules.json")),    # the answer for texas
        FakeResponse({"hits": 0, "items": []}),                  # the answer for empty
    ])                                                           # late is never asked about
    out_dir = tmp_path / "data"
    code = main(["emit", str(path), "--out", str(out_dir)], http=http, clock=clock(STARTED, FINISHED))
    return code, path, http, out_dir / "runs" / "20261223T130501Z"


def test_emit_prints_what_nasa_reports_near_each_site(tmp_path, capsys):
    code, _, http, run_dir = run_three_sites(tmp_path)
    assert code == 0
    assert len(http.calls) == 2
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert cells(lines[0]) == ["site_id", "EMIT record", "plumes within 5 km", "seen on (UTC)"]
    assert cells(lines[1]) == ["texas", "whole (30 of 30 days)", "1", "2025-09-22"]
    assert cells(lines[2]) == ["empty", "whole (30 of 30 days)", "0"]
    assert cells(lines[3]) == ["late", "none (0 of 92 days)", "not searched", "the record ends on 2026-08-31"]
    assert f"Table:      {run_dir / 'emit_plumes.csv'}" in out
    assert f"Run record: {run_dir / 'run.json'}" in out
    assert "It does not say\nwhere the gas came from." in out
    assert "This step cannot tell these\napart yet." in out


def test_emit_writes_one_table_of_plumes(tmp_path):
    _, _, _, run_dir = run_three_sites(tmp_path)
    lines = (run_dir / "emit_plumes.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == (
        "site_id,granule_id,observed_at,distance_km,plume_id,cloud_cover_pct,software_version,"
        "metadata_url,quicklook_url,cmr_concept_id,revision_date"
    )
    assert len(lines) == 2
    assert lines[1].startswith(
        "texas,EMIT_L2B_CH4PLM_002_20250922T204933_003374,2025-09-22T20:49:33+00:00,0.0,3374,9,v0.1.2,https://"
    )
    assert lines[1].endswith(",G3961087459-LPCLOUD,2026-02-04T17:31:02.516000+00:00")


def test_emit_keeps_nasa_raw_pages_for_every_site_it_asked_about(tmp_path):
    _, _, _, run_dir = run_three_sites(tmp_path)
    saved = sorted(path.relative_to(run_dir).as_posix() for path in (run_dir / "raw").rglob("*.json"))
    assert saved == ["raw/emit_cmr/site_0001/page_0001.json", "raw/emit_cmr/site_0002/page_0001.json"]


def test_emit_writes_a_run_record(tmp_path):
    _, path, _, run_dir = run_three_sites(tmp_path)
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    table_hash = hashlib.sha256((run_dir / "emit_plumes.csv").read_bytes()).hexdigest()

    assert record["tool"] == "fluxara-check"
    assert record["command"] == "emit"
    assert record["code"]["version"] == "0.1.0"
    assert record["started_at"] == "2026-12-23T13:05:01+00:00"
    assert record["finished_at"] == "2026-12-23T13:05:09+00:00"
    assert record["site_list"] == {
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "sites": 3,
    }
    assert record["emit"] == {
        "product": "EMITL2BCH4PLM",
        "version": "002",
        "search_url": "https://cmr.earthdata.nasa.gov/search/granules.umm_json",
        "page_size": 500,
        "radius_km": 5.0,
    }
    assert record["table"]["file"] == "emit_plumes.csv"
    assert record["table"]["rows"] == 1
    assert record["table"]["sha256"] == table_hash

    texas, empty, late = record["sites"]
    assert (texas["number"], texas["site_id"], texas["latitude"], texas["start"]) == (1, "texas", 32.2412, "2025-09-01")
    assert texas["emit_record"] == {
        "answer": "whole", "days_in_record": 30, "days_asked": 30,
        "reason": "the whole period is inside the record",
    }
    assert texas["search"]["within_radius"] == 1
    assert texas["search"]["raw_pages"] == "raw/emit_cmr/site_0001"
    assert texas["search"]["asked"]["temporal"] == "2025-09-01T00:00:00Z,2025-09-30T23:59:59Z"
    assert (empty["search"]["in_box"], empty["search"]["within_radius"]) == (0, 0)
    assert late["search"] is None
    assert late["emit_record"]["answer"] == "none"


def test_emit_with_a_smaller_radius(tmp_path, capsys):
    # This site lies about 2.8 km east of the plume outline.
    path = save(tmp_path, HEADER + "east,32.2412,-102.01193,2025-09-01,2025-09-30\n")
    http = FakeHTTP([FakeResponse(load_fixture("emit_cmr_granules.json"))])
    code = main(
        ["emit", str(path), "--radius-km", "2", "--out", str(tmp_path / "data")],
        http=http, clock=clock(STARTED, FINISHED),
    )
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert cells(lines[0])[2] == "plumes within 2 km"
    assert cells(lines[1]) == ["east", "whole (30 of 30 days)", "0"]


@pytest.mark.parametrize("value", ["0", "51", "far", "-1"])
def test_emit_refuses_a_radius_outside_its_range(tmp_path, capsys, value):
    path = save(tmp_path, THREE_SITES)
    with pytest.raises(SystemExit) as stopped:
        main(["emit", str(path), "--radius-km", value], http=FakeHTTP([]))
    assert stopped.value.code == 2
    assert "must be a number from 0.1 to 50" in capsys.readouterr().err


def test_emit_with_a_bad_site_list_asks_nasa_nothing_and_writes_nothing(tmp_path, capsys):
    path = save(tmp_path, HEADER + "a,95,-102.0,2026-07-01,2026-09-30\n")
    http = FakeHTTP([])
    assert main(["emit", str(path), "--out", str(tmp_path / "data")], http=http) == 2
    assert http.calls == []
    assert not (tmp_path / "data").exists()
    assert "has 1 problem(s)" in capsys.readouterr().err


@pytest.mark.parametrize("failure", [
    requests.ConnectionError("no route to host"),
    FakeResponse({"errors": ["too busy"]}, status=503),
])
def test_emit_says_so_when_nasa_cannot_be_reached(tmp_path, capsys, failure):
    path = save(tmp_path, THREE_SITES)
    code = main(
        ["emit", str(path), "--out", str(tmp_path / "data")],
        http=FakeHTTP([failure]), clock=clock(STARTED, FINISHED),
    )
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "NASA's search service did not answer as expected" in captured.err
    assert not (tmp_path / "data" / "runs" / "20261223T130501Z" / "emit_plumes.csv").exists()
