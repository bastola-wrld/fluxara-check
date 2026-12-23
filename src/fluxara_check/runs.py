"""A run: one folder for everything one command produced, and a record of how it was made."""
import json
import pathlib
import platform
import subprocess

from fluxara_check import __version__

STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
# On 23 Dec 2026 an emit run for a site before EMIT's record took under a second, and the
# report started after it in the same second found its folder taken. A run that starts in the
# same second as an earlier one gets -2, -3 and so on after the time. Such names still sort
# after the earlier run and before any run of a later second.
MOST_RUNS_PER_SECOND = 99


def start_run(out_dir, started):
    """Make the folder out_dir/runs/<UTC time> for this run and return it. Never reuses one."""
    runs = pathlib.Path(out_dir) / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime(STAMP_FORMAT)
    for number in range(1, MOST_RUNS_PER_SECOND + 1):
        run_dir = runs / (stamp if number in (1,) else f"{stamp}-{number}")
        try:
            run_dir.mkdir()
        except FileExistsError:
            continue
        return run_dir
    raise FileExistsError(f"{MOST_RUNS_PER_SECOND} runs already started at {stamp}")


def ask_git(*words):
    """Run one git command in the folder of this code. None when git cannot answer."""
    here = pathlib.Path(__file__).resolve().parent
    try:
        answer = subprocess.run(
            ["git", "-C", str(here), *words],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.strip() if answer.returncode == 0 else None


def code_version():
    """
    Which code made a result: the package version, the git commit when there is one,
    whether files were changed since that commit, and the Python version.
    """
    commit = ask_git("rev-parse", "HEAD") or None
    changed = ask_git("status", "--porcelain") if commit else None
    return {
        "version": __version__,
        "commit": commit,
        "changed_since_commit": bool(changed) if commit else None,
        "python": platform.python_version(),
    }


def write_run_record(run_dir, record):
    """Save the run record as run.json in the run folder and return its path."""
    path = pathlib.Path(run_dir) / "run.json"
    text = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")
    return path
