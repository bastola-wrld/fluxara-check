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
    # The real case of 23 Dec 2026: emit and report started in the same second.
    first = start_run(tmp_path, STARTED)
    (first / "run.json").write_text("{}", encoding="utf-8")
    second = start_run(tmp_path, STARTED)
    third = start_run(tmp_path, STARTED)
    assert (first.name, second.name, third.name) == ("20261223T130501Z", "20261223T130501Z-2", "20261223T130501Z-3")
    assert (first / "run.json").read_text(encoding="utf-8") == "{}"  # the earlier run is not touched
    later = start_run(tmp_path, STARTED.replace(second=2))
    assert sorted(path.name for path in (tmp_path / "runs").iterdir()) == [first.name, second.name, third.name, later.name]


def test_too_many_runs_in_one_second_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr("fluxara_check.runs.MOST_RUNS_PER_SECOND", 2)
    start_run(tmp_path, STARTED)
    start_run(tmp_path, STARTED)
    with pytest.raises(FileExistsError, match="2 runs already started at 20261223T130501Z"):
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
