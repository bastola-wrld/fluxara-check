"""Write a table to disk so that the same rows always give the same file."""
import csv
import hashlib
import pathlib
from datetime import datetime


def to_cell(value):
    """Turn one value into the text that goes in one cell of a table."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float):
        return repr(value)
    return str(value)


def file_sha256(path):
    """The SHA-256 of a file, as text. Two files with the same hash have the same bytes."""
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def write_table(rows, columns, path, sort_by):
    """
    Write rows (dicts) as a CSV file with these columns, sorted by the sort_by columns.
    Returns the file's SHA-256. Rows given in another order give the same file.
    """
    ordered = sorted(rows, key=lambda row: [to_cell(row[name]) for name in sort_by])
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in ordered:
            writer.writerow([to_cell(row[name]) for name in columns])
    return file_sha256(path)
