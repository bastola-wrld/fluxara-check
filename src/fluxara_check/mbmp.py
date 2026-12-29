"""
Is band 12 darker near the site than on an earlier pass, where band 11 has not changed?

Methane absorbs light in band 12 of Sentinel 2 much more than in band 11. The comparison
follows the multi band multi pass method (MBMP) of Varon et al. 2021, Atmos. Meas. Tech. 14,
2771-2785, doi:10.5194/amt-14-2771-2021, read on 23 Dec 2026: for each pass, band 12 is fitted
to band 11 over the square, and the change of band 12 against that fit on earlier passes of
the same tile and orbit is taken away. What is left is darker where band 12 lost light.
With several earlier passes, the middle value of their changes is taken away, pixel by pixel,
so that one earlier pass that holds a plume itself does not hide or mirror the plume.

A dark patch is an observation. Methane makes one, and so can other things. It names no source.
"""
import numpy

# Scene classes kept for the comparison (see judge.CLASSES): dark area, vegetation, not
# vegetated, unclassified. Everything else, cloud, shadow, water, snow and no data, is left
# out in both passes. On 23 Dec 2026 a square of 1 Sep 2025 over the first demo site had 7.8
# percent cloud or shadow outside the middle 1 km, and it showed as large dark blobs.
KEEP = (2, 4, 5, 7)

# A hot spot is a pixel where band 12 is above band 11 and more than twice the middle value of
# band 12 in the square. On 23 Dec 2026, over the first demo site, the ground had band 12 at
# 0.77 to 0.79 of band 11 on seven passes. On 21 Sep 2025 one pixel 391 m from the site had
# band 12 at 9580 and 1.44 times band 11, and its neighbour 13487, where the square's middle
# value is about 3700. A hot flame does that. Hot spots and HOT_GROW pixels around them are
# left out and counted. The flame of 21 Sep 2025 covered 13 pixels, and its warm edge still
# changed band 12 by 4 to 17 percent 60 to 72 m from the nearest hot pixel, so 5 pixels
# (100 m) around a hot spot are left out.
HOT_RATIO = 1.0
HOT_FACTOR = 2.0
HOT_GROW = 5

# A pixel is dark when it is more than DARK_SIGMAS times the noise below zero, and band 11
# changed by no more than B11_SIGMAS times its own noise. The noise is the spread of the whole
# square, measured from the median distance so that changed fields do not inflate it.
DARK_SIGMAS = 2.0
B11_SIGMAS = 3.0
# A patch is dark pixels that touch, also by a corner. It counts near the site when one of its
# pixels lies within NEAR_M of the site, it has at least SMALLEST_PATCH pixels, and it is bigger
# than the biggest bright patch within NEAR_M of the site. Methane only darkens band 12, so a
# bright patch made by the same rule turned round shows what the ground alone makes that day.
# Checked on 23 Dec 2026 against the Stanford controlled releases of 2021 near Ehrenberg,
# Arizona (Sherwin et al. 2023, doi:10.1038/s41598-023-30761-2), 18 pairs of passes:
# * the release of 7.18 t/h of 19 Oct 2021 made dark patches of 42 and 35 pixels within 500 m
#   against two clean passes, but at 3 times the noise only 22 and 18, under 30;
# * on 8 pairs of passes before the releases the biggest dark patch within 500 m had 9 pixels,
#   while within 1 km fields made two of 181 and 116 pixels that the old rule counted;
# * bright patches anywhere in the square reached 3288 pixels in changed fields and would have
#   hidden the release of 19 Oct against 9 Oct, while within 500 m they had at most 5 pixels.
# Releases of 5.02, 3.49, 1.68 and 1.39 t/h made no patch of 30 pixels. The rates are the five
# minute means of Sherwin et al.'s data (D-072).
SMALLEST_PATCH = 30
NEAR_M = 500.0
PIXEL_M = 20.0
# Methane darkens band 12 only, so a dark patch counts only where band 11 under it, as its
# middle value, moved by no more than B11_PATCH_NOISES times the noise of band 11 (D-054). On
# 23 Dec 2026, at the Stanford site of 2022 near Casa Grande, Arizona (Sherwin et al. 2024,
# doi:10.5194/amt-17-765-2024), where the limits above were not set, 3 of 22 compared passes
# had a dark patch of 49 to 117 pixels near the site, two of them before any release. Band 11
# under them moved by 1.16, 1.43 and 1.44 times its noise; under the release of 7.18 t/h of
# 19 Oct 2021 at Ehrenberg it moved by 0.35 times. Both sites have now set limits.
B11_PATCH_NOISES = 1.0
# Scene classes for cloud shadow, medium and high cloud and thin cirrus. Pixels within
# CLOUD_GAP pixels (100 m) of them on the pass or any earlier pass are left out (D-055). On
# 3 Nov 2022 at Casa Grande a dark patch of 99 pixels lay along the edge of a cloud shadow, 57
# percent of it within 100 m of pixels ESA classed as cloud or shadow.
CLOUDY = (3, 8, 9, 10)
CLOUD_GAP = 5
# Fewer pixels than this share of the square kept in both passes: not compared.
FEWEST_KEPT = 0.5


def robust_noise(values):
    """The spread of values from the median distance to their median, scaled like a standard deviation."""
    if values.size == 0:
        return float("nan")
    return float(1.4826 * numpy.median(numpy.abs(values - numpy.median(values))))


def grow(mask, pixels):
    """A mask grown by this many pixels in every direction, corners included."""
    grown = mask.copy()
    rows, cols = mask.shape
    for step_row in range(-pixels, pixels + 1):
        for step_col in range(-pixels, pixels + 1):
            shifted = numpy.zeros_like(mask)
            shifted[max(step_row, 0):rows + min(step_row, 0), max(step_col, 0):cols + min(step_col, 0)] = mask[
                max(-step_row, 0):rows + min(-step_row, 0), max(-step_col, 0):cols + min(-step_col, 0)
            ]
            grown |= shifted
    return grown


def hot_spots(b11, b12, kept):
    """Pixels far brighter in band 12 than the ground and brighter than in band 11."""
    if not kept.any():
        return numpy.zeros_like(kept)
    bright = b12 > HOT_FACTOR * numpy.median(b12[kept])
    return bright & (b12 > HOT_RATIO * b11) & (b11 > 0)


def single_pass(b11, b12, used):
    """
    Band 12 fitted to band 11 over the used pixels, and the change of band 12 against the fit.
    Returns the change, nan where not used, and the fitted factor.
    """
    c = float((b11[used] * b12[used]).sum() / (b11[used] ** 2).sum())
    fitted = numpy.where(used, c * b11, 1.0)
    return numpy.where(used, (b12 - fitted) / fitted, numpy.nan), c


def patches(mask):
    """The groups of True pixels that touch, also by a corner, each as a list of (row, col)."""
    seen = numpy.zeros_like(mask)
    found = []
    rows, cols = mask.shape
    for start in zip(*numpy.nonzero(mask), strict=True):
        if seen[start]:
            continue
        seen[start] = True
        group, waiting = [], [start]
        while waiting:
            row, col = waiting.pop()
            group.append((int(row), int(col)))
            for next_row in range(row - 1, row + 2):
                for next_col in range(col - 1, col + 2):
                    if 0 <= next_row < rows and 0 <= next_col < cols and mask[next_row, next_col] and not seen[next_row, next_col]:
                        seen[next_row, next_col] = True
                        waiting.append((next_row, next_col))
        found.append(group)
    return found


def nearest_m(pixels, site_row, site_col):
    """How far the nearest of these pixels lies from the site pixel, in metres, centre to centre."""
    return min(((row - site_row) ** 2 + (col - site_col) ** 2) ** 0.5 for row, col in pixels) * PIXEL_M


def compare(target, references, site_row, site_col):
    """
    Compare a pass with one or more earlier passes of the same tile and orbit. Each is a dict
    with the squares b11, b12 and scl, of the same size and map grid; references is one such
    dict or a list of them. site_row and site_col give the site's pixel in the square. Returns
    the facts, the MBMP picture under "picture", and the pixels of the dark patch near the site
    under "patch_mask" (None when there is none).
    """
    if isinstance(references, dict):
        references = [references]
    if not references:
        raise ValueError("no earlier pass to compare with")
    t11, t12 = (numpy.asarray(target[key], dtype="float64") for key in ("b11", "b12"))
    earlier = [{key: numpy.asarray(part[key], dtype="float64") for key in ("b11", "b12")} for part in references]
    shapes = [t11, t12, target["scl"], *(part[key] for part in earlier for key in ("b11", "b12")), *(part["scl"] for part in references)]
    if not all(numpy.shape(array) == t11.shape for array in shapes):
        raise ValueError("the squares of the passes differ in size")
    kept_t = numpy.isin(target["scl"], KEEP) & (t11 > 0) & (t12 > 0)
    kept_r = numpy.ones_like(kept_t)
    hot_r = numpy.zeros_like(kept_t)
    cloudy = numpy.isin(target["scl"], CLOUDY)
    for part, raw in zip(earlier, references, strict=True):
        kept = numpy.isin(raw["scl"], KEEP) & (part["b11"] > 0) & (part["b12"] > 0)
        hot_r |= hot_spots(part["b11"], part["b12"], kept)
        kept_r &= kept
        cloudy |= numpy.isin(raw["scl"], CLOUDY)
    hot_t = hot_spots(t11, t12, kept_t)
    used = kept_t & kept_r & ~grow(hot_t | hot_r, HOT_GROW) & ~grow(cloudy, CLOUD_GAP)

    facts = {
        "comparison": "not compared",
        "references": len(references),
        "kept_pct": round(100 * float(used.mean()), 1),
        "hot_pixels_target": int(hot_t.sum()),
        "hot_pixels_reference": int(hot_r.sum()),
        "hot_nearest_m": None,
        "noise": None,
        "b11_noise": None,
        "dark_pixels": None,
        "bright_patch_pixels": None,
        "patch_pixels": None,
        "patch_strength": None,
        "patch_lowest": None,
        "patch_distance_m": None,
        "patch_b11_change": None,
        "moved_patch_pixels": None,
        "compare_problem": None,
        "picture": numpy.full(t11.shape, numpy.nan),
        "patch_mask": None,
    }
    hot = list(zip(*numpy.nonzero(hot_t | hot_r), strict=True))
    if hot:
        facts["hot_nearest_m"] = round(nearest_m(hot, site_row, site_col))
    if used.mean() < FEWEST_KEPT:
        facts["compare_problem"] = f"only {facts['kept_pct']:g} percent of the square is clear ground in both passes"
        return facts

    change_t, _ = single_pass(t11, t12, used)
    change_r = numpy.median([single_pass(part["b11"], part["b12"], used)[0] for part in earlier], axis=0)
    picture = change_t - change_r
    noise = robust_noise(picture[used])
    r11 = numpy.median([part["b11"] for part in earlier], axis=0)
    b11_change = numpy.where(used, t11 / numpy.where(used, r11, 1.0), numpy.nan)
    b11_change = b11_change / numpy.median(b11_change[used]) - 1
    b11_noise = robust_noise(b11_change[used])
    steady = used & (numpy.abs(numpy.nan_to_num(b11_change)) <= B11_SIGMAS * b11_noise)
    dark = steady & (numpy.nan_to_num(picture) < -DARK_SIGMAS * noise)
    bright = steady & (numpy.nan_to_num(picture) > DARK_SIGMAS * noise)
    ground = max((len(group) for group in patches(bright) if nearest_m(group, site_row, site_col) <= NEAR_M), default=0)

    big = [
        group for group in patches(dark)
        if len(group) >= SMALLEST_PATCH and len(group) > ground and nearest_m(group, site_row, site_col) <= NEAR_M
    ]
    moved = [group for group in big if abs(b11_middle(b11_change, group)) > B11_PATCH_NOISES * b11_noise]
    near = [group for group in big if group not in moved]
    facts.update({
        "noise": round(noise, 4),
        "b11_noise": round(b11_noise, 4),
        "dark_pixels": int(dark.sum()),
        "bright_patch_pixels": ground,
        "moved_patch_pixels": max((len(group) for group in moved), default=0),
        "picture": picture,
    })
    if not near:
        facts["comparison"] = "no dark patch near the site"
        return facts
    biggest = max(near, key=lambda group: (len(group), -nearest_m(group, site_row, site_col)))
    values = numpy.array([picture[row, col] for row, col in biggest])
    mask = numpy.zeros(t11.shape, dtype=bool)
    mask[tuple(numpy.array(biggest).T)] = True
    facts.update({
        "patch_mask": mask,
        "comparison": "dark patch near the site",
        "patch_pixels": len(biggest),
        "patch_strength": round(float(values.mean()), 4),
        "patch_lowest": round(float(values.min()), 4),
        "patch_distance_m": round(nearest_m(biggest, site_row, site_col)),
        "patch_b11_change": round(b11_middle(b11_change, biggest), 4),
    })
    return facts


def clear_ground(scl):
    """The pixels of a square the comparison can use: ground classes, at least CLOUD_GAP pixels from cloud or shadow."""
    scl = numpy.asarray(scl)
    return numpy.isin(scl, KEEP) & ~grow(numpy.isin(scl, CLOUDY), CLOUD_GAP)


def b11_middle(b11_change, group):
    """The middle value of the change of band 11 under the pixels of a patch."""
    return float(numpy.median([b11_change[row, col] for row, col in group]))
