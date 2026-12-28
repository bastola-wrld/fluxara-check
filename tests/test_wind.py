"""The ERA5 wind at a pass (step 15). Every file here is made up; the numbers are known."""
import json
import math
from datetime import UTC, datetime

import netCDF4
import numpy
import pytest
from test_report import MADE, SITE_ID, make_emit, make_fetch, patch_on_disk

from fluxara_check import report, wind
from fluxara_check.cli import WIND_COLUMNS, main
from fluxara_check.tables import file_sha256

# The grid of the probe of 28 December 2026 around Ehrenberg: 0.25 degrees, latitudes from north to south
LATS = numpy.array([34.0, 33.75, 33.5, 33.25])
LONS = numpy.array([-114.75, -114.5, -114.25, -114.0])
PASS = datetime(2021, 10, 19, 18, 13, 59, 24000, tzinfo=UTC)


def plane(hour, lat, lon, a, b, c, d):
    """A wind part that changes in a straight line with time, latitude and longitude, so blending it is exact."""
    return a + b * hour + c * lat + d * lon


def grid_of(area):
    """The 0.25 degree grid points the CDS sends for an area (north, west, south, east), north first."""
    north, west, south, east = area
    lats = numpy.arange(math.floor(north * 4), math.ceil(south * 4) - 1, -1) / 4
    lons = numpy.arange(math.ceil(west * 4), math.floor(east * 4) + 1) / 4
    return lats, lons


def write_era5(path, times, versions=None, u=(1.0, 0.1, 0.5, -0.2), v=(-2.0, -0.3, 0.4, 0.1), sp=(99000.0, -50.0, 0.0, 0.0),
               lats=LATS, lons=LONS):
    """An ERA5 file laid out as the CDS sent it on 28 December 2026: valid_time in seconds, expver as text."""
    with netCDF4.Dataset(path, "w") as data:
        data.createDimension("valid_time", len(times))
        data.createDimension("latitude", len(lats))
        data.createDimension("longitude", len(lons))
        variable = data.createVariable("valid_time", "i8", ("valid_time",))
        variable.units = "seconds since 1970-01-01"
        variable[:] = [int(moment.timestamp()) for moment in times]
        data.createVariable("latitude", "f8", ("latitude",))[:] = lats
        data.createVariable("longitude", "f8", ("longitude",))[:] = lons
        expver = data.createVariable("expver", str, ("valid_time",))
        for index, code in enumerate(versions or ["0001"] * len(times)):
            expver[index] = code
        hours = numpy.array([moment.hour + moment.minute / 60 for moment in times])
        grid = numpy.meshgrid(lats, lons, indexing="ij")
        for name, parts in (("u10", u), ("v10", v), ("sp", sp)):
            values = numpy.stack([plane(hour, grid[0], grid[1], *parts) for hour in hours])
            data.createVariable(name, "f4", ("valid_time", "latitude", "longitude"))[:] = values
    return path


def hours(*numbers, day=19):
    return [datetime(2021, 10, day, number, tzinfo=UTC) for number in numbers]


class FakeCDS:
    """Stands in for the CDS client: writes the file a request asks for and keeps the requests."""

    def __init__(self, versions=None, fail=None):
        self.asked, self.versions, self.fail = [], versions, fail

    def retrieve(self, name, request, target):
        self.asked.append((name, request))
        if self.fail:
            raise self.fail
        day = datetime(int(request["year"][0]), int(request["month"][0]), int(request["day"][0]), tzinfo=UTC)
        times = [day.replace(hour=int(text[:2])) for text in request["time"]]
        lats, lons = grid_of(request["area"])
        write_era5(target, times, self.versions, lats=lats, lons=lons)


def test_the_compass_names_sixteen_points():
    assert [wind.compass(degrees) for degrees in (0, 11.2, 11.3, 90, 180, 270, 340, 359)] == [
        "north", "north", "north-northeast", "east", "south", "west", "north-northwest", "north",
    ]


def test_speed_and_the_direction_the_wind_comes_from():
    blowing_south = wind.Wind(u=0.0, v=-3.0, surface_pressure_pa=0, hours=(), versions=("0001",), points=())
    assert (blowing_south.speed, blowing_south.from_deg) == (3.0, 0.0)
    ehrenberg = wind.Wind(u=0.96, v=-2.65, surface_pressure_pa=0, hours=(), versions=("0005",), points=())
    assert ehrenberg.from_deg == pytest.approx(340.1, abs=0.1)
    assert ehrenberg.speed == pytest.approx(2.82, abs=0.01)
    assert (ehrenberg.calm, ehrenberg.version) == (False, "ERA5T")
    assert wind.Wind(u=1.0, v=1.0, surface_pressure_pa=0, hours=(), versions=("0001", "0005"), points=()).calm
    assert wind.Wind(0, 0, 0, (), ("0001", "0005"), ()).version == "ERA5 and ERA5T"
    assert wind.Wind(0, 0, 0, (), ("0009",), ()).version == "ERA5 expver 0009"


def test_the_hours_around_a_pass():
    assert wind.hours_around(PASS) == tuple(hours(18, 19))
    assert wind.hours_around(datetime(2021, 10, 19, 18, tzinfo=UTC)) == tuple(hours(18, 18))


def test_the_request_is_the_one_the_cds_answered_on_28_december_2026():
    assert wind.requests_for(33.630645, -114.48915, PASS) == [(PASS.date(), {
        "product_type": ["reanalysis"],
        "variable": ["10m_u_component_of_wind", "10m_v_component_of_wind", "surface_pressure"],
        "year": ["2021"], "month": ["10"], "day": ["19"], "time": ["18:00", "19:00"],
        "data_format": "netcdf", "download_format": "unarchived",
        "area": [34.13, -114.99, 33.13, -113.99],
    })]


def test_a_pass_before_midnight_asks_for_two_days():
    found = wind.requests_for(33.6, -114.5, datetime(2021, 12, 31, 23, 40, tzinfo=UTC))
    assert [(day.isoformat(), request["year"], request["month"], request["day"], request["time"]) for day, request in found] == [
        ("2021-12-31", ["2021"], ["12"], ["31"], ["23:00"]),
        ("2022-01-01", ["2022"], ["01"], ["01"], ["00:00"]),
    ]


def test_an_era5_file_is_read_with_its_versions(tmp_path):
    fields = wind.read_era5(write_era5(tmp_path / "a.nc", hours(18, 19), ["0005", "0001"]))
    assert fields["times"] == hours(18, 19)
    assert fields["versions"] == ["0005", "0001"]
    assert fields["u10"].shape == (2, 4, 4)
    assert fields["u10"][0, 1, 1] == pytest.approx(plane(18, 33.75, -114.5, 1.0, 0.1, 0.5, -0.2), abs=1e-4)


def test_a_file_without_the_wind_is_refused(tmp_path):
    path = tmp_path / "b.nc"
    with netCDF4.Dataset(path, "w") as data:
        data.createDimension("valid_time", 1)
        data.createVariable("valid_time", "i8", ("valid_time",))[:] = [0]
    with pytest.raises(wind.WindError, match="lacks latitude, longitude, sp, u10, v10"):
        wind.read_era5(path)


def test_the_wind_is_blended_over_the_four_points_and_the_two_hours(tmp_path):
    fields = wind.read_era5(write_era5(tmp_path / "a.nc", hours(17, 18, 19, 20)))
    lat, lon = 33.630645, -114.48915
    at = wind.wind_at(fields, lat, lon, PASS)
    hour = 18 + (13 + 59.024 / 60) / 60
    assert at.u == pytest.approx(plane(hour, lat, lon, 1.0, 0.1, 0.5, -0.2), abs=1e-4)
    assert at.v == pytest.approx(plane(hour, lat, lon, -2.0, -0.3, 0.4, 0.1), abs=1e-4)
    assert at.surface_pressure_pa == pytest.approx(plane(hour, lat, lon, 99000.0, -50.0, 0.0, 0.0), abs=0.05)
    assert at.hours == tuple(hours(18, 19))
    assert sorted((p[0], p[1]) for p in at.points) == [(33.5, -114.5), (33.5, -114.25), (33.75, -114.5), (33.75, -114.25)]
    assert sum(p[2] for p in at.points) == pytest.approx(1.0, abs=1e-3)


def test_a_site_on_a_grid_point_at_a_whole_hour_takes_that_value(tmp_path):
    fields = wind.read_era5(write_era5(tmp_path / "a.nc", hours(18, 19)))
    at = wind.wind_at(fields, 33.75, -114.5, datetime(2021, 10, 19, 18, tzinfo=UTC))
    assert at.u == pytest.approx(float(fields["u10"][0, 1, 1]), abs=1e-6)
    assert at.hours == tuple(hours(18))


@pytest.mark.parametrize(("lat", "lon", "moment", "why"), [
    (35.0, -114.5, PASS, "latitude 35.0 is outside the ERA5 grid"),
    (33.6, -113.0, PASS, "longitude -113.0 is outside the ERA5 grid"),
    (33.6, -114.5, datetime(2021, 10, 19, 19, 30, tzinfo=UTC), "no wind for 2021-10-19 19:00 and 20:00 UTC"),
])
def test_no_wind_is_made_up_outside_the_file(tmp_path, lat, lon, moment, why):
    fields = wind.read_era5(write_era5(tmp_path / "a.nc", hours(18, 19)))
    with pytest.raises(wind.WindError, match=why):
        wind.wind_at(fields, lat, lon, moment)


def test_two_days_are_joined_by_time(tmp_path):
    late = wind.read_era5(write_era5(tmp_path / "a.nc", [datetime(2021, 12, 31, 23, tzinfo=UTC)], ["0001"]))
    early = wind.read_era5(write_era5(tmp_path / "b.nc", [datetime(2022, 1, 1, 0, tzinfo=UTC)], ["0005"]))
    joined = wind.join([early, late])
    assert [moment.isoformat() for moment in joined["times"]] == ["2021-12-31T23:00:00+00:00", "2022-01-01T00:00:00+00:00"]
    assert joined["versions"] == ["0001", "0005"]
    at = wind.wind_at(joined, 33.6, -114.5, datetime(2021, 12, 31, 23, 30, tzinfo=UTC))
    assert at.versions == ("0001", "0005")


def test_the_files_are_fetched_kept_and_read(tmp_path):
    client = FakeCDS(versions=["0005", "0005"])
    fields, files = wind.fetch_era5(client, 33.630645, -114.48915, PASS, tmp_path / "era5")
    assert [name for name, _ in client.asked] == ["reanalysis-era5-single-levels"]
    assert [item["file"].name for item in files] == ["era5_20211019_18_19.nc"]
    assert fields["versions"] == ["0005", "0005"]


def test_the_line_under_a_dark_patch():
    facts = {"speed_ms": 2.817, "from_deg": 340.1, "source": "ERA5T", "calm": False}
    assert wind.wind_text(facts) == (
        "  * Wind at the pass, 10 m above the ground: about 2.8 m/s from the north-northwest (ERA5T, the weather"
        " model of ECMWF, not measured at the site)."
    )
    assert wind.wind_text(dict(facts, speed_ms=1.4, calm=True)).endswith(
        " Below 2 m/s the wind is too calm and too uncertain to work out a rate."
    )


def wind_command(tmp_path, client, env="CDSAPI_KEY=abc:123\n"):
    runs = tmp_path / "data" / "runs"
    patch_on_disk(runs)
    (tmp_path / ".env").write_text(env, encoding="utf-8")
    later = MADE.replace(minute=5)
    return runs, main(["wind", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: later,
                      env_path=tmp_path / ".env", cds=lambda key: client)


def test_the_wind_command_keeps_the_wind_of_each_dark_patch(tmp_path, capsys):
    client = FakeCDS()
    runs, code = wind_command(tmp_path, client)
    assert code == 0
    run_dir = runs / "20261223T200500Z"
    rows = report.read_rows(run_dir / "wind.csv")
    assert list(rows[0]) == WIND_COLUMNS
    row = rows[0]
    assert (row["product_id"], row["problem"], row["source"], row["expver"]) == ("S2C_EARLIER_T13SGR", "", "ERA5", "0001;0001")
    lat, lon = 32.2412, -102.0489
    assert client.asked[0][1]["area"] == [round(lat + 0.5, 2), round(lon - 0.5, 2), round(lat - 0.5, 2), round(lon + 0.5, 2)]
    assert row["era5_files"] == "raw/era5/pass_001/era5_20250922_17_18.nc"
    assert row["era5_sha256"] == file_sha256(run_dir / row["era5_files"])
    record = json.loads((run_dir / "run.json").read_text())
    assert record["command"] == "wind"
    assert record["inputs"]["fetch"]["run"] == "20261223T192834Z"
    assert record["tables"]["wind"]["sha256"] == file_sha256(run_dir / "wind.csv")
    assert record["wind"]["calm_below_ms"] == 2.0
    out = capsys.readouterr().out
    assert "abc:123" not in out and "abc:123" not in (run_dir / "run.json").read_text()
    assert f"{SITE_ID}: 1 dark patch in fetch run 20261223T192834Z" in out


def test_without_a_key_nothing_is_asked(tmp_path, capsys):
    client = FakeCDS()
    _, code = wind_command(tmp_path, client, env="CDSE_USERNAME=someone\n")
    assert (code, client.asked) == (2, [])
    assert "No CDSAPI_KEY in .env" in capsys.readouterr().err


def test_a_refusal_is_kept_without_the_key(tmp_path):
    runs, code = wind_command(tmp_path, FakeCDS(fail=RuntimeError("403 Forbidden for key abc:123: accept the licence")))
    assert code == 0
    row = report.read_rows(runs / "20261223T200500Z" / "wind.csv")[0]
    assert row["problem"] == "RuntimeError: 403 Forbidden for key [key]: accept the licence"


def wind_report(tmp_path, client, commit_changed=False):
    runs, _ = wind_command(tmp_path, client)
    record_path = runs / "20261223T200500Z" / "run.json"
    record = json.loads(record_path.read_text())
    record["code"] = {"version": "0.1.0", "commit": "1234567890abcdef", "changed_since_commit": commit_changed, "python": "3.12"}
    record_path.write_text(json.dumps(record))
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE.replace(minute=10)) == 0
    run_dir = runs / "20261223T201000Z"
    return (run_dir / "report.md").read_text(encoding="utf-8"), json.loads((run_dir / "run.json").read_text())


def test_the_report_gives_the_wind_under_the_dark_patch(tmp_path, capsys):
    text, record = wind_report(tmp_path, FakeCDS(versions=["0005", "0005"]))
    lines = text.splitlines()
    place = next(n for n, line in enumerate(lines) if line.startswith("* 2025-09-22 13SGR"))
    assert lines[place + 2].startswith("  * Wind at the pass, 10 m above the ground: about ")
    assert "(ERA5T, the weather model of ECMWF, not measured at the site)." in lines[place + 2]
    assert "  but no rate in tonnes per hour is worked out from it yet." in text
    assert "* Wind run 20261223T200500Z, commit 1234567: wind.csv sha256 " in text
    assert "* Contains modified Copernicus Climate Change Service information 2025." in text
    assert "* Neither the European Union, ECMWF nor NASA has reviewed or endorsed this report." in text
    assert [item["command"] for item in record["inputs"]] == ["emit", "fetch", "wind"]
    assert "Wind:       given for 1 of 1 dark patch" in capsys.readouterr().out
    for word in ("leak", "prove", "first", "emitter", "culprit", "violat", "operator", "polluter", "guilty"):
        assert word not in text.lower()


def test_a_wind_run_from_changed_code_is_passed_over(tmp_path):
    text, record = wind_report(tmp_path, FakeCDS(), commit_changed=True)
    assert "Wind at the pass" not in text
    assert "* wind run 20261223T200500Z: made from code changed since commit 1234567" in text
    assert "Tonnes per hour need the wind, which is not used yet." in text
    assert [item["command"] for item in record["inputs"]] == ["emit", "fetch"]


def test_a_pass_without_a_wind_says_why(tmp_path):
    text, _ = wind_report(tmp_path, FakeCDS(fail=RuntimeError("the queue is full")))
    assert "  * No wind: RuntimeError: the queue is full." in text
    assert "Climate Change Service" not in text


def test_a_wind_run_of_another_fetch_run_is_not_used(tmp_path):
    runs, _ = wind_command(tmp_path, FakeCDS())
    record_path = runs / "20261223T200500Z" / "run.json"
    record = json.loads(record_path.read_text())
    record["inputs"]["fetch"]["squares_sha256"] = "0" * 64
    record_path.write_text(json.dumps(record))
    fetch = (runs / "20261223T192834Z", json.loads((runs / "20261223T192834Z" / "run.json").read_text()))
    found, skipped = report.choose_wind(runs, SITE_ID, fetch)
    assert found is None
    assert skipped == [("20261223T200500Z", "wind", "made from another version of fetch run 20261223T192834Z")]


def test_without_a_dark_patch_nothing_is_asked_and_no_key_is_needed(tmp_path, capsys):
    runs = tmp_path / "data" / "runs"
    make_emit(runs, "20261223T193628Z")
    make_fetch(runs, "20261223T192834Z")
    client = FakeCDS()
    code = main(["wind", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE,
                env_path=tmp_path / "no.env", cds=lambda key: client)
    assert (code, client.asked) == (0, [])
    assert report.read_rows(runs / "20261223T200000Z" / "wind.csv") == []
    assert f"{SITE_ID}: 0 dark patches in fetch run 20261223T192834Z" in capsys.readouterr().out
