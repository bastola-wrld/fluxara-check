"""Tests for run folders and run records."""
import json
import re
from datetime import UTC, datetime

import pytest

from fluxara_check.runs import code_version, start_run, write_run_record

STARTED = datetime(2026, 12, 23, 13, 5, 1, tzinfo=UTC)


def test_a_run_gets_its_own_folder_named_by_the_time(tmp_path):
    run_dir = start_run(tmp_path / "data", STARTED)
    assert run_dir == tmp_path / "data" / "runs" / "20261223T130501Z"
    assert run_dir.is_dir()


def test_a_run_folder_is_never_used_twice(tmp_path):
    start_run(tmp_path, STARTED)
    with pytest.raises(FileExistsError):
        start_run(tmp_path, STARTED)


def test_the_run_record_is_readable_and_sorted(tmp_path):
    path = write_run_record(tmp_path, {"zebra": 1, "apple": {"b": 2, "a": "caf\u00e9"}})
    text = path.read_text(encoding="utf-8")
    assert path.name == "run.json"
    assert json.loads(text) == {"zebra": 1, "apple": {"b": 2, "a": "caf\u00e9"}}
    assert text.index('"apple"') < text.index('"zebra"')      # keys are sorted
    assert "caf\u00e9" in text                                # letters are kept as they are
    assert text.endswith("}\n")


def test_code_version_names_the_package_the_commit_and_python():
    version = code_version()
    assert set(version) == {"version", "commit", "changed_since_commit", "python"}
    assert version["version"] == "0.1.0"
    assert re.fullmatch(r"\d+\.\d+\.\d+.*", version["python"])
    if version["commit"] is None:
        assert version["changed_since_commit"] is None
    else:
        assert re.fullmatch(r"[0-9a-f]{40}", version["commit"])
        assert version["changed_since_commit"] in (True, False)
