"""Tests for writing tables: the same rows must always give the same file."""
import hashlib
from datetime import UTC, datetime

from fluxara_check.tables import file_sha256, to_cell, write_table

COLUMNS = ["site_id", "seen", "distance_km", "cloud"]
ROWS = [
    {"site_id": "b", "seen": datetime(2025, 9, 22, 20, 49, 33, tzinfo=UTC), "distance_km": 0.0, "cloud": 9},
    {"site_id": "a", "seen": datetime(2026, 8, 29, 9, 0, 46, tzinfo=UTC), "distance_km": 2.829, "cloud": 0},
    {"site_id": "a", "seen": datetime(2025, 1, 2, 3, 4, 5, 600000, tzinfo=UTC), "distance_km": 1.5, "cloud": None},
]


def test_cells():
    assert to_cell(None) == ""                       # missing is empty, never "None"
    assert to_cell(0) == "0"                         # zero is a real value
    assert to_cell(0.0) == "0.0"
    assert to_cell(0.1 + 0.2) == "0.30000000000000004"   # a float comes back exactly
    assert to_cell("v0.1.2") == "v0.1.2"
    assert to_cell(datetime(2025, 1, 2, 3, 4, 5, 600000, tzinfo=UTC)) == "2025-01-02T03:04:05.600000+00:00"


def test_table_is_sorted_and_has_fixed_columns(tmp_path):
    path = tmp_path / "deep" / "table.csv"
    write_table(ROWS, COLUMNS, path, sort_by=["site_id", "seen"])
    assert path.read_text(encoding="utf-8") == (
        "site_id,seen,distance_km,cloud\n"
        "a,2025-01-02T03:04:05.600000+00:00,1.5,\n"
        "a,2026-08-29T09:00:46+00:00,2.829,0\n"
        "b,2025-09-22T20:49:33+00:00,0.0,9\n"
    )


def test_hash_does_not_depend_on_the_order_of_the_rows(tmp_path):
    first = write_table(ROWS, COLUMNS, tmp_path / "a.csv", sort_by=["site_id", "seen"])
    again = write_table(ROWS, COLUMNS, tmp_path / "b.csv", sort_by=["site_id", "seen"])
    reverse = write_table(list(reversed(ROWS)), COLUMNS, tmp_path / "c.csv", sort_by=["site_id", "seen"])
    assert first == again == reverse
    assert first == hashlib.sha256((tmp_path / "a.csv").read_bytes()).hexdigest()
    assert first == file_sha256(tmp_path / "a.csv")


def test_a_table_without_rows_still_has_its_header(tmp_path):
    write_table([], COLUMNS, tmp_path / "empty.csv", sort_by=["site_id"])
    assert (tmp_path / "empty.csv").read_text(encoding="utf-8") == "site_id,seen,distance_km,cloud\n"


def test_text_with_commas_and_quotes_survives(tmp_path):
    import csv

    rows = [{"site_id": "a", "seen": 'said "hi", twice', "distance_km": 1.0, "cloud": 1}]
    path = tmp_path / "t.csv"
    write_table(rows, COLUMNS, path, sort_by=["site_id"])
    with path.open(encoding="utf-8", newline="") as handle:
        assert list(csv.reader(handle))[1] == ["a", 'said "hi", twice', "1.0", "1"]
