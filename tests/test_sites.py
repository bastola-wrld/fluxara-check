"""Tests for reading a customer's site list."""
from datetime import date

import pytest

from fluxara_check.sites import Site, SiteListError, read_sites

HEADER = "site_id,latitude,longitude,start,end\n"
GOOD = HEADER + "a,32.0,-102.0,2026-07-01,2026-09-30\nb,-26.2,28.0,2025-01-01,2025-03-31\n"


def save(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "sites.csv"
    path.write_text(text, encoding=encoding)
    return path


def problems_in(tmp_path, text):
    with pytest.raises(SiteListError) as caught:
        read_sites(save(tmp_path, text))
    return caught.value.problems


# A good list

def test_reads_sites_in_file_order(tmp_path):
    sites = read_sites(save(tmp_path, GOOD))
    assert sites == [
        Site("a", 32.0, -102.0, date(2026, 7, 1), date(2026, 9, 30)),
        Site("b", -26.2, 28.0, date(2025, 1, 1), date(2025, 3, 31)),
    ]


def test_days_counts_both_end_days(tmp_path):
    sites = read_sites(save(tmp_path, GOOD))
    assert sites[0].days == 92          # July 31, August 31, September 30
    one_day = Site("x", 0.0, 0.0, date(2026, 1, 5), date(2026, 1, 5))
    assert one_day.days == 1


def test_accepts_a_file_saved_by_excel(tmp_path):
    # Excel puts a hidden mark at the start, and people leave spaces around values.
    text = " site_id , latitude,longitude ,start,end\n a , 32.0 ,-102.0, 2026-07-01 ,2026-09-30\n"
    sites = read_sites(save(tmp_path, text, encoding="utf-8-sig"))
    assert sites == [Site("a", 32.0, -102.0, date(2026, 7, 1), date(2026, 9, 30))]


def test_ignores_extra_columns_and_empty_rows(tmp_path):
    text = (
        "name,site_id,latitude,longitude,start,end,note\n"
        "Plant one,a,32,-102,2026-07-01,2026-09-30,ask Sam\n"
        ",,,,,,\n"
        "\n"
    )
    sites = read_sites(save(tmp_path, text))
    assert [site.site_id for site in sites] == ["a"]
    assert sites[0].latitude == 32.0


def test_reads_the_ground_height_when_given(tmp_path):
    text = (
        "site_id,latitude,longitude,start,end,elevation_m\n"
        "a,32.0,-102.0,2026-07-01,2026-09-30,812.5\n"
        "b,-26.2,28.0,2025-01-01,2025-03-31,\n"
    )
    first, second = read_sites(save(tmp_path, text))
    assert first.elevation_m == 812.5 and second.elevation_m is None
    assert read_sites(save(tmp_path, GOOD))[0].elevation_m is None  # no column: none


def test_a_wrong_ground_height_is_named(tmp_path):
    text = "site_id,latitude,longitude,start,end,elevation_m\na,32,-102,2026-07-01,2026-09-30,high\nb,32,-102,2026-07-01,2026-09-30,9500\n"
    found = problems_in(tmp_path, text)
    assert found == [
        "Line 2: elevation_m 'high' must be empty or a number of m from -500 to 9000",
        "Line 3: elevation_m '9500' must be empty or a number of m from -500 to 9000",
    ]


# A list with problems

def test_missing_columns_are_named(tmp_path):
    problems = problems_in(tmp_path, "site_id,lat,lon,start\na,1,2,2026-01-01\n")
    assert problems == ["Line 1 must name these columns: latitude, longitude, end"]


@pytest.mark.parametrize("text", ["", HEADER, HEADER + ",,,,\n"])
def test_a_list_without_sites_is_refused(tmp_path, text):
    problems = problems_in(tmp_path, text)
    assert len(problems) == 1
    assert "no sites" in problems[0] or "Line 1" in problems[0]


@pytest.mark.parametrize("value", ["91", "-90.5", "north", "", "nan", "1e1", "3_2", '"32,5"'])
def test_bad_latitude_is_refused(tmp_path, value):
    problems = problems_in(tmp_path, HEADER + f"a,{value},-102.0,2026-07-01,2026-09-30\n")
    assert len(problems) == 1
    assert problems[0].startswith("Line 2: latitude ")
    assert "from -90 to 90" in problems[0]


@pytest.mark.parametrize("value", ["181", "-180.01", "east"])
def test_bad_longitude_is_refused(tmp_path, value):
    problems = problems_in(tmp_path, HEADER + f"a,32.0,{value},2026-07-01,2026-09-30\n")
    assert problems == [f"Line 2: longitude {value!r} must be a number from -180 to 180"]


@pytest.mark.parametrize("value", ["01/07/2026", "2026-02-30", "20260701", "2026-7-1", "July"])
def test_bad_days_are_refused(tmp_path, value):
    problems = problems_in(tmp_path, HEADER + f"a,32.0,-102.0,{value},{value}\n")
    assert problems == [
        f"Line 2: start {value!r} must be a day written as YYYY-MM-DD",
        f"Line 2: end {value!r} must be a day written as YYYY-MM-DD",
    ]


def test_limits_of_the_globe_are_allowed(tmp_path):
    text = HEADER + "a,90,180,2026-01-01,2026-01-01\nb,-90,-180,2026-01-01,2026-01-01\n"
    sites = read_sites(save(tmp_path, text))
    assert [(site.latitude, site.longitude) for site in sites] == [(90.0, 180.0), (-90.0, -180.0)]


@pytest.mark.parametrize("site_id", ["plant-07", "Plant 7", "Usine Nord 2", "a.b_c-d", "7", "井戸1"])
def test_plain_site_ids_are_accepted(tmp_path, site_id):
    sites = read_sites(save(tmp_path, HEADER + f"{site_id},32.0,-102.0,2026-07-01,2026-09-30\n"))
    assert sites[0].site_id == site_id


@pytest.mark.parametrize("site_id", [
    "=SUM(A1)", "+cmd", "-x", "@home", ".hidden", "a/b", "a\\b", "a;b", "a=b", '"a,b"', "x" * 65,
])
def test_site_ids_that_a_spreadsheet_or_a_folder_could_misread_are_refused(tmp_path, site_id):
    problems = problems_in(tmp_path, HEADER + f"{site_id},32.0,-102.0,2026-07-01,2026-09-30\n")
    assert len(problems) == 1
    assert problems[0].startswith("Line 2: site_id ")
    assert "must start with a letter or digit" in problems[0]


def test_start_after_end_is_refused(tmp_path):
    problems = problems_in(tmp_path, HEADER + "a,32.0,-102.0,2026-09-30,2026-07-01\n")
    assert problems == ["Line 2: start 2026-09-30 is after end 2026-07-01"]


def test_a_site_id_used_twice_names_the_first_line(tmp_path):
    text = GOOD + "a,10.0,10.0,2026-01-01,2026-01-31\n"
    assert problems_in(tmp_path, text) == ["Line 4: site_id 'a' is already used on line 2"]


def test_every_problem_is_reported_in_one_go(tmp_path):
    text = (
        HEADER
        + ",95,-102.0,2026-07-01,2026-09-30\n"      # no id, bad latitude
        + "b,-26.2,28.0,2025-01-01,2025-03-31\n"    # fine
        + "c,10.0,200,2026-01-01,soon\n"            # bad longitude, bad end
    )
    assert problems_in(tmp_path, text) == [
        "Line 2: site_id is empty",
        "Line 2: latitude '95' must be a number from -90 to 90",
        "Line 4: longitude '200' must be a number from -180 to 180",
        "Line 4: end 'soon' must be a day written as YYYY-MM-DD",
    ]
