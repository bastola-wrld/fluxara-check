"""Tests for the command line."""
import hashlib
import json
import pathlib
import re
from datetime import UTC, date, datetime

import pytest
import requests
from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check.cli import describe, main
from fluxara_check.coverage import RecordCheck
from fluxara_check.sites import Site

EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "examples" / "sites.csv"
HEADER = "site_id,latitude,longitude,start,end\n"
STARTED = datetime(2026, 12, 23, 13, 5, 1, tzinfo=UTC)
FINISHED = datetime(2026, 12, 23, 13, 5, 9, tzinfo=UTC)
THREE_SITES = HEADER + (
    "texas,32.2412,-102.0489,2025-09-01,2025-09-30\n"  # on a plume NASA reports
    "empty,10.0,10.0,2025-09-01,2025-09-30\n"  # NASA reports nothing here
    "late,31.8,6.0,2026-10-01,2026-12-31\n"  # after the end of the plume list
)
NOTHING = {"hits": 0, "items": []}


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


def nasa(*payloads):
    """A fake NASA that gives these answers, one for each question, in order."""
    return FakeHTTP([FakeResponse(payload) for payload in payloads])


def scene_over(latitude, longitude, start, end):
    """A scene answer made from the real version 003 one, moved to another place and time."""
    payload = load_fixture("emit_enh_003.json")
    umm = payload["items"][0]["umm"]
    umm["GranuleUR"] = "EMIT_L2B_CH4ENH_003_MOVED"
    umm["TemporalExtent"]["RangeDateTime"] = {"BeginningDateTime": start, "EndingDateTime": end}
    corners = [(-0.3, -0.3), (0.3, -0.3), (0.3, 0.3), (-0.3, 0.3), (-0.3, -0.3)]
    umm["SpatialExtent"]["HorizontalSpatialDomain"]["Geometry"]["GPolygons"][0]["Boundary"]["Points"] = [
        {"Longitude": longitude + east, "Latitude": latitude + north} for east, north in corners
    ]
    return payload


def run_emit(tmp_path, sites, http, *options):
    path = save(tmp_path, sites)
    out_dir = tmp_path / "data"
    code = main(["emit", str(path), "--out", str(out_dir), *options], http=http, clock=clock(STARTED, FINISHED))
    return code, path, out_dir / "runs" / "20261223T130501Z"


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

def three_sites_nasa():
    return nasa(
        load_fixture("emit_cmr_granules.json"),  # texas: the plume list
        load_fixture("emit_enh_002.json"),  # texas: scenes, version 002
        load_fixture("emit_enh_003.json"),  # texas: scenes, version 003
        NOTHING, NOTHING, NOTHING,  # empty: plume list, scenes 002, scenes 003
        NOTHING,  # late: scenes 003 only
    )


def test_emit_says_when_emit_looked_and_what_the_plume_list_holds(tmp_path, capsys):
    http = three_sites_nasa()
    code, _, run_dir = run_emit(tmp_path, THREE_SITES, http)
    assert code == 0
    assert len(http.calls) == 7
    asked = [(call[1]["params"]["short_name"], call[1]["params"]["version"]) for call in http.calls]
    assert asked == [
        ("EMITL2BCH4PLM", "002"), ("EMITL2BCH4ENH", "002"), ("EMITL2BCH4ENH", "003"),
        ("EMITL2BCH4PLM", "002"), ("EMITL2BCH4ENH", "002"), ("EMITL2BCH4ENH", "003"),
        ("EMITL2BCH4ENH", "003"),
    ]
    out = capsys.readouterr().out
    assert out.splitlines()[:9] == [
        "texas: 2025-09-01 to 2025-09-30, 30 days",
        "  EMIT looked on 1 day: 2025-09-22",
        "  NASA's plume list: 1 plume within 5 km, on 2025-09-22",
        "empty: 2025-09-01 to 2025-09-30, 30 days",
        "  EMIT looked on 0 days",
        "  NASA's plume list: no plume within 5 km",
        "late: 2026-10-01 to 2026-12-31, 92 days",
        (
            "  EMIT looked on 0 days (it could look on 84 of the 92 days:"
            " days after 2026-12-23 had not happened when this run was made)"
        ),
        "  NASA's plume list: not searched (the record ends on 2026-08-31)",
    ]
    for label, name in (("Plumes:", "emit_plumes.csv"), ("Looks:", "emit_looks.csv"), ("Run record:", "run.json")):
        assert re.search(f"^{label} +{re.escape(str(run_dir / name))}$", out, flags=re.MULTILINE)
    assert len(re.findall("^ +sha256 [0-9a-f]{64}$", out, flags=re.MULTILINE)) == 2
    assert "its outline may be too wide and the site may lie outside\nthe picture." in out
    assert "When EMIT did not look, nothing is known." in out
    assert "It does not say where the gas\ncame from." in out


def test_emit_writes_a_table_of_plumes_and_a_table_of_looks(tmp_path):
    _, _, run_dir = run_emit(tmp_path, THREE_SITES, three_sites_nasa())
    plumes = (run_dir / "emit_plumes.csv").read_text(encoding="utf-8").splitlines()
    assert plumes[0] == (
        "site_id,granule_id,observed_at,distance_km,plume_id,cloud_cover_pct,software_version,"
        "metadata_url,quicklook_url,cmr_concept_id,revision_date"
    )
    assert len(plumes) == 2
    assert plumes[1].startswith(
        "texas,EMIT_L2B_CH4PLM_002_20250922T204933_003374,2025-09-22T20:49:33+00:00,0.0,3374,9,v0.1.2,https://"
    )
    looks = (run_dir / "emit_looks.csv").read_text(encoding="utf-8").splitlines()
    header = (
        "site_id,started_at,ended_at,granule_v002,granule_v003,cloud_cover_v002,cloud_cover_v003,"
        "orbit,scene,solar_zenith,plumes_within_radius,quicklook_url"
    )
    texas = (
        "texas,2025-09-22T20:49:33+00:00,2025-09-22T20:49:45+00:00,"
        "EMIT_L2B_CH4ENH_002_20250922T204933_2526514_006,EMIT_L2B_CH4ENH_003_20250922T204933,"
        "77,9,2526514,6,44.26,1,"
        "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-public/EMITL2BCH4ENH.003/"
        "EMIT_L2B_CH4ENH_003_20250922T204933/EMIT_L2B_CH4ENH_003_20250922T204933.png"
    )
    assert looks == [header, texas]


def test_emit_keeps_every_raw_page_under_its_site(tmp_path):
    _, _, run_dir = run_emit(tmp_path, THREE_SITES, three_sites_nasa())
    saved = sorted(path.relative_to(run_dir).as_posix() for path in (run_dir / "raw").rglob("*.json"))
    assert saved == [
        "raw/site_0001/emit_plumes/page_0001.json",
        "raw/site_0001/emit_scenes/v002/page_0001.json",
        "raw/site_0001/emit_scenes/v003/page_0001.json",
        "raw/site_0002/emit_plumes/page_0001.json",
        "raw/site_0002/emit_scenes/v002/page_0001.json",
        "raw/site_0002/emit_scenes/v003/page_0001.json",
        "raw/site_0003/emit_scenes/v003/page_0001.json",
    ]


def test_emit_writes_a_run_record(tmp_path):
    _, path, run_dir = run_emit(tmp_path, THREE_SITES, three_sites_nasa())
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))

    assert (record["tool"], record["command"]) == ("fluxara-check", "emit")
    assert record["code"]["version"] == "0.1.0"
    assert record["started_at"] == "2026-12-23T13:05:01+00:00"
    assert record["finished_at"] == "2026-12-23T13:05:09+00:00"
    assert record["site_list"] == {
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "sites": 3,
    }
    assert record["emit"] == {
        "search_url": "https://cmr.earthdata.nasa.gov/search/granules.umm_json",
        "page_size": 500,
        "plume_product": "EMITL2BCH4PLM",
        "plume_version": "002",
        "radius_km": 5.0,
        "scene_product": "EMITL2BCH4ENH",
        "scene_versions": ["002", "003"],
        "scene_search_km": 30.0,
    }
    for name in ("plumes", "looks"):
        table = record["tables"][name]
        assert table["file"] == f"emit_{name}.csv"
        assert table["rows"] == 1
        assert table["sha256"] == hashlib.sha256((run_dir / table["file"]).read_bytes()).hexdigest()

    texas, empty, late = record["sites"]
    assert (texas["number"], texas["site_id"], texas["latitude"], texas["start"]) == (1, "texas", 32.2412, "2025-09-01")
    assert texas["raw_pages"] == "raw/site_0001"
    assert texas["plume_list"] == {
        "answer": "whole", "days_in_record": 30, "days_asked": 30,
        "reason": "the whole period is inside the record",
    }
    assert texas["scenes"] == texas["plume_list"]
    assert texas["plume_search"]["within_radius"] == 1
    assert texas["plume_search"]["asked"]["temporal"] == "2025-09-01T00:00:00Z,2025-09-30T23:59:59Z"
    assert texas["look_search"] == {
        "pages": 2, "entries": 2, "outside_outline": 0, "skipped": [], "looks": 1,
        "version_002_only": 0, "plumes_without_a_look": 0,
    }
    assert (empty["plume_search"]["within_radius"], empty["look_search"]["looks"]) == (0, 0)
    assert late["plume_search"] is None
    assert late["plume_list"]["answer"] == "none"
    assert late["scenes"] == {
        "answer": "part", "days_in_record": 84, "days_asked": 92,
        "reason": "days after 2026-12-23 had not happened when this run was made",
    }
    assert late["look_search"]["pages"] == 1


def test_emit_across_the_end_of_the_plume_list(tmp_path, capsys):
    sites = HEADER + "past,-26.2411,28.0353,2026-08-01,2026-09-30\n"
    http = nasa(
        load_fixture("emit_cmr_newest.json"),
        NOTHING,
        scene_over(-26.2411, 28.0353, "2026-08-29T09:00:46Z", "2026-08-29T09:00:58Z"),
    )
    code, _, run_dir = run_emit(tmp_path, sites, http)
    assert code == 0
    assert capsys.readouterr().out.splitlines()[:3] == [
        "past: 2026-08-01 to 2026-09-30, 61 days",
        "  EMIT looked on 1 day: 2026-08-29",
        (
            "  NASA's plume list: 1 plume within 5 km, on 2026-08-29"
            " (the list covers 31 of the 61 days: the record ends on 2026-08-31)"
        ),
    ]
    look = (run_dir / "emit_looks.csv").read_text(encoding="utf-8").splitlines()[1].split(",")
    assert look[:6] == ["past", "2026-08-29T09:00:46+00:00", "2026-08-29T09:00:58+00:00", "", "EMIT_L2B_CH4ENH_003_MOVED", ""]
    assert look[10] == "1"  # the plume of that pass


def test_emit_marks_the_days_that_only_version_002_knows(tmp_path, capsys):
    sites = HEADER + "texas,32.2412,-102.0489,2025-09-01,2025-09-30\n"
    http = nasa(NOTHING, load_fixture("emit_enh_002.json"), NOTHING)
    code, _, run_dir = run_emit(tmp_path, sites, http)
    assert code == 0
    assert capsys.readouterr().out.splitlines()[:4] == [
        "texas: 2025-09-01 to 2025-09-30, 30 days",
        "  EMIT looked on 1 day: 2025-09-22",
        "  Note: on 1 of these days only version 002 knows the scene, and its outline may be too wide: 2025-09-22",
        "  NASA's plume list: no plume within 5 km",
    ]
    look = (run_dir / "emit_looks.csv").read_text(encoding="utf-8").splitlines()[1].split(",")
    assert look[3:5] == ["EMIT_L2B_CH4ENH_002_20250922T204933_2526514_006", ""]
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["sites"][0]["look_search"]["version_002_only"] == 1


def test_emit_names_a_plume_from_a_pass_without_a_look(tmp_path, capsys):
    sites = HEADER + "texas,32.2412,-102.0489,2025-09-01,2025-09-30\n"
    code, _, _ = run_emit(tmp_path, sites, nasa(load_fixture("emit_cmr_granules.json"), NOTHING, NOTHING))
    assert code == 0
    assert capsys.readouterr().out.splitlines()[:4] == [
        "texas: 2025-09-01 to 2025-09-30, 30 days",
        "  EMIT looked on 0 days",
        "  NASA's plume list: 1 plume within 5 km, on 2025-09-22",
        "  Note: 1 plume nearby was seen in a pass that has no look at the site itself",
    ]


# The lines for one site

SEPTEMBER = Site("s", 32.0, -102.0, date(2025, 9, 1), date(2025, 9, 30))
WHOLE = RecordCheck("whole", 30, "the whole period is inside the record")


def moment(day, second=0):
    return datetime(2025, 9, day, 10, 0, second, tzinfo=UTC)


def test_a_day_is_less_sure_only_when_none_of_its_looks_is_in_version_003():
    looks = [
        {"started_at": moment(3), "granule_v003": None},
        {"started_at": moment(14), "granule_v003": None},
        {"started_at": moment(14, 12), "granule_v003": "NEW"},  # the same pass, next scene
        {"started_at": moment(22), "granule_v003": "NEW"},
    ]
    lines = describe(SEPTEMBER, 5.0, WHOLE, WHOLE, [], looks, [])
    assert lines[1:] == [
        "  EMIT looked on 3 days: 2025-09-03, 2025-09-14, 2025-09-22",
        "  Note: on 1 of these days only version 002 knows the scene, and its outline may be too wide: 2025-09-03",
        "  NASA's plume list: no plume within 5 km",
    ]


def test_two_plumes_without_a_look_are_named_in_the_plural():
    plumes = [{"observed_at": moment(5)}, {"observed_at": moment(22)}]
    lines = describe(SEPTEMBER, 5.0, WHOLE, WHOLE, plumes, [], plumes)
    assert lines[1:] == [
        "  EMIT looked on 0 days",
        "  NASA's plume list: 2 plumes within 5 km, on 2025-09-05, 2025-09-22",
        "  Note: 2 plumes nearby were seen in a pass that has no look at the site itself",
    ]


def test_emit_asks_nothing_about_a_site_emit_cannot_see(tmp_path, capsys):
    sites = HEADER + (
        "north,57.5,1.5,2025-06-01,2025-06-30\n"
        "pause,38.5,54.2,2022-10-01,2022-12-31\n"
        "early,32.0,-102.0,2022-08-01,2022-08-31\n"
    )
    http = nasa(NOTHING, NOTHING, NOTHING)  # only the last site is asked about
    code, _, _ = run_emit(tmp_path, sites, http)
    assert code == 0
    assert len(http.calls) == 3
    assert capsys.readouterr().out.splitlines()[:9] == [
        "north: 2025-06-01 to 2025-06-30, 30 days",
        "  EMIT could not look: EMIT data stop at 54 degrees north and south",
        "  NASA's plume list: not searched (EMIT data stop at 54 degrees north and south)",
        "pause: 2022-10-01 to 2022-12-31, 92 days",
        "  EMIT could not look: EMIT recorded no data from 2022-09-13 to 2023-01-06",
        "  NASA's plume list: not searched (EMIT recorded no data from 2022-09-13 to 2023-01-06)",
        "early: 2022-08-01 to 2022-08-31, 31 days",
        "  EMIT looked on 0 days (it could look on 23 of the 31 days: the record starts on 2022-08-09)",
        (
            "  NASA's plume list: no plume within 5 km"
            " (the list covers 23 of the 31 days: the record starts on 2022-08-09)"
        ),
    ]


def test_emit_with_a_smaller_radius(tmp_path, capsys):
    # This site lies about 2.8 km east of the plume outline, and inside the scene.
    sites = HEADER + "east,32.2412,-102.01193,2025-09-01,2025-09-30\n"
    http = nasa(
        load_fixture("emit_cmr_granules.json"),
        load_fixture("emit_enh_002.json"),
        load_fixture("emit_enh_003.json"),
    )
    code, _, _ = run_emit(tmp_path, sites, http, "--radius-km", "2")
    assert code == 0
    assert capsys.readouterr().out.splitlines()[:3] == [
        "east: 2025-09-01 to 2025-09-30, 30 days",
        "  EMIT looked on 1 day: 2025-09-22",
        "  NASA's plume list: no plume within 2 km",
    ]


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
    code, _, run_dir = run_emit(tmp_path, THREE_SITES, FakeHTTP([failure]))
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "NASA's search service did not answer as expected" in captured.err
    assert not (run_dir / "emit_plumes.csv").exists()
