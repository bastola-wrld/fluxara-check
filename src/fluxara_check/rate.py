"""
The rate that would explain a dark patch, in tonnes of methane per hour, with its range.

The integrated mass enhancement method of Varon et al. (2018, doi:10.5194/amt-11-5673-2018):
the methane in the patch (kg) times an effective wind (m/s) over the size of the patch (m),

    Q = 3600 * kg * Ueff / L,   L = the square root of the patch's area (their Eq. 11),

with Varon et al.'s effective wind for Sentinel 2 (2021, doi:10.5194/amt-14-2771-2021, Eq. 8),

    Ueff = 0.33 * U10 + 0.45 m/s.

Varon et al. fitted it for their own plume mask (columns above the 95th percentile of the scene,
smoothed with a 3 x 3 median filter) and GEOS-FP winds. Fluxara uses its own dark patch and ERA5
winds (D-073), so step 17 measures what that changes.

The range is one standard deviation, the parts added in quadrature (D-074):
* the wind: 0.33 times WIND_ERROR_MS over Ueff;
* the effective wind formula: MODEL_ERROR;
* the methane table: TABLE_ERROR;
* the scene: the spread of the methane the same patch shape holds elsewhere in the square.

A rate is an estimate from one picture and a weather model's wind. It says nothing about who or
what released the gas.
"""
import math

import numpy

from fluxara_check.methane import pixel_kg

ALPHA = 0.33
BETA_MS = 0.45
# Varon et al. 2018, Sect. 7: the error of a model's 10 m wind against airport stations, 2.5 m/s
# for plumes of a few minutes, as these are. ERA5's own error is measured in step 17.
WIND_ERROR_MS = 2.5
# Gorrono et al. 2023 (doi:10.5194/amt-16-89-2023): the effective wind fit scatters by 10 to 20
# percent; the upper end is taken.
MODEL_ERROR = 0.20
# The table read 4 to 10 percent stronger than Varon et al.'s values (D-065).
TABLE_ERROR = 0.10
SECONDS_PER_HOUR = 3600.0


def effective_wind(u10):
    """Varon et al. 2021, Eq. 8: the effective wind in m/s for a 10 m wind in m/s."""
    return ALPHA * u10 + BETA_MS


def work_out(kg, pixels, u10, scene_kg=None, pixel_m=20.0):
    """
    The rate in t/h for a patch of kg methane over pixels pixels of pixel_m, carried by a 10 m
    wind of u10 m/s, and its one standard deviation range. scene_kg is the spread in kg of the
    same patch shape laid over the rest of the square, or None when it could not be had.
    """
    if kg <= 0 or pixels <= 0:
        raise ValueError("a rate needs methane above zero in at least one pixel")
    size_m = math.sqrt(pixels * pixel_m ** 2)
    ueff = effective_wind(u10)
    t_h = SECONDS_PER_HOUR * kg * ueff / size_m / 1000.0
    parts = {
        "wind": ALPHA * WIND_ERROR_MS / ueff,
        "formula": MODEL_ERROR,
        "table": TABLE_ERROR,
    }
    if scene_kg is not None:
        parts["scene"] = scene_kg / kg
    spread = math.sqrt(sum(part ** 2 for part in parts.values()))
    return {
        "t_h": t_h,
        "low_t_h": max(t_h * (1 - spread), 0.0),
        "high_t_h": t_h * (1 + spread),
        "spread": spread,
        "parts": parts,
        "effective_wind_ms": ueff,
        "size_m": size_m,
    }


SMALLEST_SCENE_SAMPLES = 5


def scene_spread(amounts, mask, pixel_m=20.0):
    """
    How much methane the patch's shape holds elsewhere in the square, as the spread in kg of
    its sums (Varon et al. 2021, Sect. 4.1). The shape is moved in steps of its own size, kept
    away from the patch by one size and left out where any pixel has no value. Returns
    (spread_kg, samples), or (None, samples) with fewer than SMALLEST_SCENE_SAMPLES places.
    """
    rows, cols = numpy.nonzero(mask)
    height = rows.max() - rows.min() + 1
    width = cols.max() - cols.min() + 1
    top, left = rows.min(), cols.min()
    sums = []
    for new_top in range(0, amounts.shape[0] - height + 1, height):
        for new_left in range(0, amounts.shape[1] - width + 1, width):
            if abs(new_top - top) < 2 * height and abs(new_left - left) < 2 * width:
                continue
            values = amounts[rows - top + new_top, cols - left + new_left]
            if numpy.isnan(values).any():
                continue
            sums.append(float(pixel_kg(values, pixel_m).sum()))
    if len(sums) < SMALLEST_SCENE_SAMPLES:
        return None, len(sums)
    return float(numpy.std(sums, ddof=1)), len(sums)


def rate_text(facts):
    """The line under a dark patch about the rate that would explain it."""
    parts = facts["parts"]
    scene = (
        f", the scene {parts['scene'] * 100:.0f}" if "scene" in parts else ", the scene not worked out"
    )
    return (
        f"  * Rate that would explain it, if the patch is one steady plume carried by that wind: about"
        f" {facts['t_h']:.1f} t/h, likely between {facts['low_t_h']:.1f} and {facts['high_t_h']:.1f} t/h"
        f" (one standard deviation: the wind {parts['wind'] * 100:.0f}, the effective wind formula"
        f" {parts['formula'] * 100:.0f}, the methane table {parts['table'] * 100:.0f}{scene} percent)."
        " It is an estimate from one picture and a weather model's wind, not a measured rate."
    )
