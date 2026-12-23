"""Can the site be seen in a square? Judged from the Level-2A scene classes around the site."""
import numpy

# The scene classes of Sentinel 2 Level-2A, as the catalogue names them in the entry of
# each SCL file (classification:classes), read on 23 Dec 2026.
CLASSES = {
    0: "no data",
    1: "saturated or defective",
    2: "dark area",
    3: "cloud shadow",
    4: "vegetation",
    5: "not vegetated",
    6: "water",
    7: "unclassified",
    8: "cloud, medium probability",
    9: "cloud, high probability",
    10: "thin cirrus",
    11: "snow",
}
NO_DATA = (0, 1)
CLOUD = (3, 8, 9, 10)
WATER = (6,)
CLEAR = (4, 5)

# The middle 1 km of the square: 25 pixels of 20 m each way from the site, 2500 pixels.
CENTRE_HALF = 25
# Chosen on 23 Dec 2026 from 11 squares of 5 sites: the clear ones had 0 percent cloud in
# the middle 1 km and the cloudy ones 42 percent or more. A first limit, to be checked.
CLOUD_LIMIT = 0.05
WATER_LIMIT = 0.5
ORDER = ("usable", "water", "cloud")  # from best to worst


def centre(values, half=CENTRE_HALF):
    """The middle of a square, half pixels each way from its centre."""
    row, col = values.shape[0] // 2, values.shape[1] // 2
    return values[row - half:row + half, col - half:col + half]


def judge(values):
    """
    The verdict for one square of scene classes, from its middle 1 km, with the shares
    behind it. no data: a pixel has no data or is defective. cloud: 5 percent or more is
    cloud, cloud shadow or thin cirrus. water: half or more is water. usable: the rest.
    """
    middle = centre(values)
    total = int(middle.size)
    counts = {
        "no_data": int(numpy.isin(middle, NO_DATA).sum()),
        "cloud": int(numpy.isin(middle, CLOUD).sum()),
        "water": int(numpy.isin(middle, WATER).sum()),
        "clear": int(numpy.isin(middle, CLEAR).sum()),
    }
    counts["other"] = total - sum(counts.values())
    if counts["no_data"]:
        verdict = "no data"
    elif counts["cloud"] >= CLOUD_LIMIT * total:
        verdict = "cloud"
    elif counts["water"] >= WATER_LIMIT * total:
        verdict = "water"
    else:
        verdict = "usable"
    return {
        "verdict": verdict,
        "no_data_pixels": counts["no_data"],
        **{f"{name}_pct": round(100 * counts[name] / total, 1) for name in ("clear", "cloud", "water", "other")},
    }


def pass_verdict(verdicts):
    """
    The verdict for one pass from the verdicts of its squares. A square with no data does
    not count when another square of the pass has data: tiles overlap, and the site can lie
    at the edge of one and inside the other. Of the rest the worst counts, because two
    tiles of one pass can disagree about cloud over the same place.
    """
    judged = [verdict for verdict in verdicts if verdict in ORDER]
    if judged:
        return max(judged, key=ORDER.index)
    return "no data" if "no data" in verdicts else "not judged"
