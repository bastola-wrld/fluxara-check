"""The rate that would explain a dark patch (step 16). The numbers are worked out by hand here."""
import json
import math

import numpy
import pytest
from test_report import MADE, SITE_ID, grey_amount, grey_table
from test_wind import FakeCDS, wind_command

from fluxara_check import methane, rate
from fluxara_check.cli import main, make_rates
from fluxara_check.report import read_rows


def test_the_effective_wind_is_varons():
    assert rate.effective_wind(2.815) == pytest.approx(0.33 * 2.815 + 0.45)
    assert rate.effective_wind(0.0) == pytest.approx(0.45)


def test_the_rate_of_the_ehrenberg_patch_by_hand():
    found = rate.work_out(190.0, 48, 2.815)
    size = math.sqrt(48 * 400)
    ueff = 0.33 * 2.815 + 0.45
    assert found["size_m"] == pytest.approx(138.56, abs=0.01)
    assert found["t_h"] == pytest.approx(3600 * 190.0 * ueff / size / 1000)
    assert found["t_h"] == pytest.approx(6.81, abs=0.01)
    wind_part = 0.33 * 2.5 / ueff
    assert found["parts"] == pytest.approx({"wind": wind_part, "formula": 0.20, "table": 0.10})
    spread = math.sqrt(wind_part ** 2 + 0.20 ** 2 + 0.10 ** 2)
    assert (found["low_t_h"], found["high_t_h"]) == (pytest.approx(found["t_h"] * (1 - spread)), pytest.approx(found["t_h"] * (1 + spread)))


def test_the_scene_adds_to_the_range():
    without = rate.work_out(190.0, 48, 2.815)
    with_scene = rate.work_out(190.0, 48, 2.815, scene_kg=38.0)
    assert with_scene["parts"]["scene"] == pytest.approx(0.2)
    assert with_scene["spread"] == pytest.approx(math.sqrt(without["spread"] ** 2 + 0.2 ** 2))
    assert with_scene["t_h"] == without["t_h"]


def test_the_low_end_never_goes_below_zero():
    found = rate.work_out(100.0, 30, 0.0)
    assert found["parts"]["wind"] > 1
    assert found["low_t_h"] == 0.0


def test_no_rate_without_methane():
    with pytest.raises(ValueError, match="methane above zero"):
        rate.work_out(0.0, 30, 3.0)


def test_the_scene_spread_of_noise_matches_its_known_size():
    noise = numpy.random.default_rng(16).normal(0.0, 0.1, (200, 200))
    mask = numpy.zeros((200, 200), dtype=bool)
    mask[90:110, 97:103] = True
    spread, samples = rate.scene_spread(noise, mask)
    expected = math.sqrt(120) * 0.1 * 400 * methane.METHANE_KG_PER_MOL
    assert samples > 100
    assert spread == pytest.approx(expected, rel=0.2)


def test_the_scene_spread_leaves_out_the_patch_and_places_without_values():
    grid = numpy.zeros((200, 200))
    grid[75:125, 95:105] = 5.0  # a plume around the patch: kept out
    grid[:, :120] = numpy.nan  # no values left of x 120
    mask = numpy.zeros((200, 200), dtype=bool)
    mask[90:110, 97:103] = True
    spread, samples = rate.scene_spread(grid, mask)
    assert samples >= 5
    assert spread == pytest.approx(0.0, abs=1e-9)


def test_too_few_places_give_no_scene_spread():
    grid = numpy.full((200, 200), numpy.nan)
    grid[:25, :25] = 0.0
    mask = numpy.zeros((200, 200), dtype=bool)
    mask[90:110, 97:103] = True
    assert rate.scene_spread(grid, mask) == (None, 4)


def test_the_rate_line():
    facts = rate.work_out(190.0, 48, 2.815, scene_kg=19.0)
    assert rate.rate_text(facts) == (
        "  * Rate that would explain it, if the patch is one steady plume carried by that wind: about 6.8 t/h,"
        f" likely between {facts['low_t_h']:.1f} and {facts['high_t_h']:.1f} t/h (one standard deviation: the wind 60,"
        " the effective wind formula 20, the methane table 10, the scene 10 percent). It is an estimate from one"
        " picture and a weather model's wind, not a measured rate."
    )
    assert "the scene not worked out" in rate.rate_text(rate.work_out(190.0, 48, 2.815))


AMOUNT = {"kg": 190.0, "pixels": 50, "outside_pixels": 2, "scene_kg": 19.0}
WIND = {"speed_ms": 2.815, "from_deg": 344.1, "source": "ERA5", "calm": False, "hours": ""}


@pytest.mark.parametrize(("amounts", "winds", "made", "why"), [
    ({"p": (None, "no table")}, {"p": (WIND, None)}, True, "there is no amount of methane"),
    ({"p": (AMOUNT, None)}, {}, False, "no wind run was made from this fetch run (fluxara-check wind)"),
    ({"p": (AMOUNT, None)}, {"p": (None, "the queue is full")}, True, "there is no wind for this pass"),
    ({"p": (AMOUNT, None)}, {}, True, "there is no wind for this pass"),
    ({"p": (AMOUNT, None)}, {"p": (dict(WIND, speed_ms=1.97, calm=True), None)}, True,
     "the wind is below 2 m/s, too calm and too uncertain"),
])
def test_why_there_is_no_rate(amounts, winds, made, why):
    assert make_rates(amounts, winds, made) == {"p": (None, why)}


def test_the_rate_uses_the_pixels_inside_the_table():
    facts, problem = make_rates({"p": (AMOUNT, None)}, {"p": (WIND, None)}, True)["p"]
    assert problem is None
    assert facts == rate.work_out(190.0, 48, 2.815, 19.0)


def test_the_report_gives_the_rate_under_the_dark_patch(tmp_path, capsys):
    runs, _ = wind_command(tmp_path, FakeCDS())
    record_path = runs / "20261223T200500Z" / "run.json"
    record = json.loads(record_path.read_text())
    record["code"] = {"version": "0.1.0", "commit": "1234567890abcdef", "changed_since_commit": False, "python": "3.12"}
    record_path.write_text(json.dumps(record))
    methane.save_table(tmp_path / "data" / "methane", grey_table(), {"note": "test"})
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE.replace(minute=10)) == 0
    run_dir = runs / "20261223T201000Z"
    text = (run_dir / "report.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    place = next(n for n, line in enumerate(lines) if line.startswith("* 2025-09-22 13SGR"))
    assert lines[place + 2].startswith("  * Wind at the pass")
    assert lines[place + 3].startswith("  * Rate that would explain it, if the patch is one steady plume carried by that wind:")
    assert "the scene 0 percent" in lines[place + 3]
    kg = 120 * grey_amount(-0.05, 3.0) * 400 * methane.METHANE_KG_PER_MOL
    speed = float(read_rows(runs / "20261223T200500Z" / "wind.csv")[0]["speed_ms"])
    expected = rate.work_out(kg, 120, speed)["t_h"]
    assert f"about {expected:.1f} t/h" in lines[place + 3]
    assert "* No measured rate. A rate is worked out from one picture" in text
    assert "* Rates by the integrated mass enhancement of Varon et al. 2018" in text
    assert "Tonnes per hour need the wind" not in text
    assert json.loads((run_dir / "run.json").read_text())["rate"]["wind_error_ms"] == 2.5
    assert "Rate:       worked out for 1 of 1 dark patch" in capsys.readouterr().out
    for word in ("leak", "prove", "first", "emitter", "culprit", "violat", "operator", "polluter", "guilty"):
        assert word not in text.lower()


def test_the_wind_command_says_what_it_waits_for(tmp_path, capsys):
    runs, code = wind_command(tmp_path, FakeCDS())
    assert code == 0
    out = capsys.readouterr().out
    assert "  2025-09-22T17:21 13SGR:\n    asking the Climate Data Store for 2025-09-22 17:00 and 18:00 UTC at " in out
    assert "a new request can wait in its queue for hours\n    got era5_20250922_17_18.nc, " in out
    row = read_rows(runs / "20261223T200500Z" / "wind.csv")[0]
    assert (row["seen_at"], row["wind_moment"]) == ("2025-09-22T17:35:22.745752+00:00", "2025-09-22T17:35:22.745752+00:00")
