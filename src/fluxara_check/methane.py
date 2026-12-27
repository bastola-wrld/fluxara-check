"""
How much methane would make the darkening that the comparison measures.

The comparison (mbmp.py) gives, for each pixel, how much band 12 changed against band 11,
taken away from the same change on earlier passes: a fraction such as -0.03. This module
turns that fraction into an amount of methane above the ground in that pixel, in mol per
square metre, and into kilograms.

It follows the radiative transfer model of Varon et al. 2021, Atmos. Meas. Tech. 14,
2771-2785, doi:10.5194/amt-14-2771-2021, section 3, read on 27 Dec 2026: clear sky, no
scattering and no thermal emission, absorption by methane, water and carbon dioxide from
HITRAN lines with a Voigt shape, the U.S. Standard Atmosphere with carbon dioxide at 410 ppm
and methane at 1875 ppb, a Lambertian ground, the extra methane in the lowest 500 m, and the
sun and view angles of each tile. Their check: doubling the methane column (0.65 mol/m2) at
sea level with the sun 40 degrees from overhead and the view straight down changes the band
ratio by -0.029 on Sentinel 2A and -0.022 on Sentinel 2B. Where this module differs from
them, the decision line in docs/DECISIONS.md says so.

The light passes the air twice, down from the sun and up to the satellite, so with flat
layers it is weakened as exp(-tau x (1/cos(sun zenith) + 1/cos(view zenith))). That sum is
the air mass factor. A table is built once, from HITRAN, for each satellite: the change of
the band ratio for many amounts of methane, ground heights and air mass factors. A pixel is
then turned into methane by looking its change up in the table.

An amount of methane is a number that would explain the darkening. It is an observation,
not proof that gas was there, and it names no source.
"""
import itertools
import json
import math
import pathlib
from datetime import UTC, datetime
from xml.etree import ElementTree

import numpy

AVOGADRO = 6.02214076e23  # molecules per mol
AIR_KG_PER_MOL = 0.0289644  # U.S. Standard Atmosphere 1976
METHANE_KG_PER_MOL = 0.01604
WATER_KG_PER_MOL = 0.018015
GRAVITY = 9.80665  # m/s2
GAS_CONSTANT = 8.314462618  # J/(mol K)

# The U.S. Standard Atmosphere 1976 up to 71 km: the base height of each layer in m, its
# temperature in K at the base and how the temperature changes with height in K per m.
# Heights here are treated as heights above sea level (the standard uses geopotential
# height, which differs by under 1 percent below 20 km).
STANDARD_LAYERS = (
    (0.0, 288.15, -0.0065),
    (11000.0, 216.65, 0.0),
    (20000.0, 216.65, 0.001),
    (32000.0, 228.65, 0.0028),
    (47000.0, 270.65, 0.0),
    (51000.0, 270.65, -0.0028),
    (71000.0, 214.65, -0.002),
)
SEA_LEVEL_PA = 101325.0

# Gases, as in Varon et al. 2021: methane 1875 ppb and carbon dioxide 410 ppm, the same at
# every height. Water: WATER_KG_M2 of water vapour in the whole column above sea level,
# falling off with height as exp(-height / WATER_SCALE_M). Varon et al. found the result
# changes by about 6 percent between 1 and 40 kg/m2 of water vapour (D-062).
METHANE_PPB = 1875.0
CARBON_DIOXIDE_PPM = 410.0
WATER_KG_M2 = 14.0
WATER_SCALE_M = 2000.0
PLUME_DEPTH_M = 500.0  # the extra methane is put in the lowest 500 m above the ground

# Layer edges in m above sea level: 250 m layers up to 3 km so that the ground can sit at
# any of the table's heights, then thicker layers up to 60 km, where less than 0.03 percent
# of the air is left above.
LAYER_EDGES_M = (
    tuple(250.0 * step for step in range(13))
    + (3500.0, 4000.0, 4500.0, 5000.0, 5500.0, 6000.0)
    + (7000.0, 8000.0, 9000.0, 10000.0, 11000.0, 12000.0)
    + (14000.0, 16000.0, 18000.0, 20000.0)
    + (25000.0, 30000.0, 35000.0, 40000.0, 50000.0, 60000.0)
)

# Wavenumber windows in cm-1 around each band. ESA's spectral response of band 11 reaches
# 1538 to 1682 nm and band 12 2065 to 2320 nm on Sentinel 2A, 2B and 2C (product metadata
# of December 2025, read by the probe of 27 Dec 2026), which is 5945 to 6502 and 4310 to
# 4843 cm-1. Lines are fetched 50 cm-1 wider on each side for their wings.
WINDOWS = {"B11": (5900.0, 6550.0), "B12": (4250.0, 4900.0)}
STEP_CM = 0.01
FETCH_MARGIN = 50.0
GASES = {"CH4": 6, "H2O": 1, "CO2": 2}  # HITRAN molecule numbers

# The table's axes.
HEIGHTS_M = tuple(250.0 * step for step in range(13))  # ground height above sea level
AIR_MASSES = tuple(2.0 + 0.25 * step for step in range(13))  # 2.0 to 5.0
AMOUNTS = (0.0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0)  # mol/m2

# The check against Varon et al. 2021, section 3.2: their band windows, their case and
# their results. Ours must be within VARON_TOLERANCE of theirs (D-063).
VARON_BOXES = {
    "sentinel-2a": {"B11": (1568.2, 1659.2), "B12": (2114.9, 2289.9)},
    "sentinel-2b": {"B11": (1563.4, 1657.4), "B12": (2093.2, 2278.2)},
}
VARON_RESULT = {"sentinel-2a": -0.029, "sentinel-2b": -0.022}  # band 12 against band 11 (their MBSP)
VARON_BAND_12 = {"sentinel-2a": -0.035, "sentinel-2b": -0.027}  # band 12 alone (their SBMP)
VARON_AMOUNT = 0.65
VARON_SUN_ZENITH = 40.0
VARON_TOLERANCE = 0.15


class TableError(Exception):
    """The methane table is missing, broken or does not cover what was asked."""


def standard_atmosphere(height_m):
    """Pressure in Pa and temperature in K at a height above sea level, U.S. Standard Atmosphere 1976."""
    if height_m < 0 or height_m > STANDARD_LAYERS[-1][0] + 15000:
        raise ValueError(f"height {height_m} m is outside the standard atmosphere used here")
    pressure = SEA_LEVEL_PA
    for number, (base, base_t, rate) in enumerate(STANDARD_LAYERS):
        top = STANDARD_LAYERS[number + 1][0] if number + 1 < len(STANDARD_LAYERS) else math.inf
        rise = min(height_m, top) - base
        factor = GRAVITY * AIR_KG_PER_MOL / GAS_CONSTANT
        if rate == 0:
            pressure *= math.exp(-factor * rise / base_t)
        else:
            pressure *= ((base_t + rate * rise) / base_t) ** (-factor / rate)
        if height_m <= top:
            return pressure, base_t + rate * rise
    raise AssertionError("not reached")


def height_from_pressure(pressure_pa):
    """The height in the standard atmosphere where the pressure is this, in m. For a ground pressure from ERA5."""
    low, high = 0.0, 20000.0
    if not standard_atmosphere(high)[0] <= pressure_pa <= SEA_LEVEL_PA:
        return 0.0 if pressure_pa > SEA_LEVEL_PA else math.nan
    for _ in range(60):
        middle = (low + high) / 2
        if standard_atmosphere(middle)[0] > pressure_pa:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def layers(edges=LAYER_EDGES_M):
    """
    The layers of the model atmosphere. Each has its bottom and top in m, the air in it in
    mol/m2 (from the pressure drop across it), and the pressure in atm and temperature in K
    used for its lines: the pressure halfway in logarithm, and the temperature at that height.
    """
    found = []
    for bottom, top in itertools.pairwise(edges):
        p_bottom, _ = standard_atmosphere(bottom)
        p_top, _ = standard_atmosphere(top)
        middle_p = math.sqrt(p_bottom * p_top)
        middle_h = height_from_pressure(middle_p) if middle_p > standard_atmosphere(20000.0)[0] else (bottom + top) / 2
        found.append({
            "bottom_m": bottom,
            "top_m": top,
            "air_mol_m2": (p_bottom - p_top) / (GRAVITY * AIR_KG_PER_MOL),
            "pressure_atm": middle_p / SEA_LEVEL_PA,
            "temperature_k": standard_atmosphere(middle_h)[1],
            "middle_m": middle_h,
        })
    return found


def gas_columns(model_layers, water_kg_m2=WATER_KG_M2):
    """mol/m2 of each gas in each layer, for a column that starts at sea level."""
    air = numpy.array([layer["air_mol_m2"] for layer in model_layers])
    shape = numpy.array([math.exp(-layer["middle_m"] / WATER_SCALE_M) for layer in model_layers])
    water = air * shape
    water *= (water_kg_m2 / WATER_KG_PER_MOL) / water.sum()
    return {
        "CH4": air * METHANE_PPB * 1e-9,
        "CO2": air * CARBON_DIOXIDE_PPM * 1e-6,
        "H2O": water,
    }


def wavenumbers(band):
    """The wavenumber grid of a band window, in cm-1."""
    low, high = WINDOWS[band]
    return numpy.round(numpy.linspace(low, high, round((high - low) / STEP_CM) + 1), 6)


def band_weights(nu, wavelengths_nm, response):
    """
    The weight of each wavenumber for a band: the spectral response at its wavelength,
    times the width in wavelength that one wavenumber step covers, so that the sum is an
    integral over wavelength. Zero outside the response.
    """
    wavelengths_nm = numpy.asarray(wavelengths_nm, dtype=float)
    response = numpy.asarray(response, dtype=float)
    at = 1e7 / nu
    weights = numpy.interp(at, wavelengths_nm, response, left=0.0, right=0.0)
    return weights * 1e7 / nu ** 2


def box_response(low_nm, high_nm):
    """A response of 1 between two wavelengths and 0 outside, at 0.01 nm, as Varon et al. used band windows."""
    wavelengths = numpy.arange(low_nm - 0.01, high_nm + 0.02, 0.01)
    return wavelengths, ((wavelengths >= low_nm) & (wavelengths <= high_nm)).astype(float)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def parse(xml_bytes, what):
    """The root of an XML file, or TableError when it is not XML."""
    try:
        return ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as error:
        raise TableError(f"the {what} is not readable XML ({error})") from None


def read_spectral_response(xml_bytes):
    """
    ESA's spectral response of bands 11 and 12 from a product metadata file (MTD_MSIL1C.xml),
    with the satellite's name as the catalogue writes it (sentinel-2a). The response is
    given at STEP nm from MIN nm.
    """
    root = parse(xml_bytes, "product metadata")
    found = {"platform": None}
    for node in root.iter():
        name = local(node.tag)
        if name == "SPACECRAFT_NAME" and node.text:
            found["platform"] = node.text.strip().lower()
        if name == "Spectral_Information" and node.get("physicalBand") in ("B11", "B12"):
            parts = {local(child.tag): child for child in node.iter()}
            if not all(key in parts for key in ("MIN", "STEP", "VALUES")):
                raise TableError(f"band {node.get('physicalBand')} has no spectral response in the product metadata")
            values = numpy.array([float(value) for value in parts["VALUES"].text.split()])
            start, step = float(parts["MIN"].text), float(parts["STEP"].text)
            found[node.get("physicalBand")] = (start + step * numpy.arange(values.size), values)
    if not found["platform"] or "B11" not in found or "B12" not in found:
        raise TableError("the product metadata does not name the satellite or lacks band 11 or 12")
    return found


def angle_grid(node):
    """A grid of angles from a Zenith element: the values, row by row, and the steps in m."""
    rows = [[float(value) for value in values.text.split()] for values in node.iter() if local(values.tag) == "VALUES"]
    steps = {local(child.tag): float(child.text) for child in node if local(child.tag) in ("COL_STEP", "ROW_STEP")}
    return numpy.array(rows, dtype=float), steps.get("COL_STEP"), steps.get("ROW_STEP")


def read_angles(xml_bytes, x, y, band_id="12"):
    """
    The sun zenith and the view zenith of band 12, in degrees, at a point of the tile given
    in the tile's map grid (x, y in m), from the tile metadata file (MTD_TL.xml). The angles
    are given on a grid of 5 km, starting at the tile's upper left corner. The nearest grid
    point is used. Each detector has its own view grid, empty (NaN) outside the strip it
    sees, so the detectors are joined. Where no detector has a value at that point, the mean
    view angle of the band is used.
    """
    root = parse(xml_bytes, "tile metadata")
    corner = None
    sun = None
    views = []
    mean_view = None
    for node in root.iter():
        name = local(node.tag)
        if name == "Geoposition" and corner is None:
            parts = {local(child.tag): float(child.text) for child in node if local(child.tag) in ("ULX", "ULY")}
            if "ULX" in parts and "ULY" in parts:
                corner = (parts["ULX"], parts["ULY"])
        if name == "Sun_Angles_Grid":
            zenith = next((child for child in node if local(child.tag) == "Zenith"), None)
            if zenith is not None:
                sun = angle_grid(zenith)
        if name == "Viewing_Incidence_Angles_Grids" and node.get("bandId") == band_id:
            zenith = next((child for child in node if local(child.tag) == "Zenith"), None)
            if zenith is not None:
                views.append(angle_grid(zenith)[0])
        if name == "Mean_Viewing_Incidence_Angle" and node.get("bandId") == band_id:
            values = {local(child.tag): child.text for child in node}
            if values.get("ZENITH_ANGLE"):
                mean_view = float(values["ZENITH_ANGLE"])
    if corner is None or sun is None or not views:
        raise TableError("the tile metadata lacks the corner, the sun angles or the view angles of band 12")
    grid, col_step, row_step = sun
    col = round((x - corner[0]) / col_step)
    row = round((corner[1] - y) / row_step)
    if not (0 <= row < grid.shape[0] and 0 <= col < grid.shape[1]):
        raise TableError(f"the point {x:.0f}, {y:.0f} is outside the tile's angle grid")
    sun_zenith = float(grid[row, col])
    found = [view[row, col] for view in views if view.shape == grid.shape and not math.isnan(view[row, col])]
    view_zenith = float(numpy.mean(found)) if found else mean_view
    if view_zenith is None:
        raise TableError("no view angle of band 12 at the point and no mean view angle")
    return sun_zenith, view_zenith


def air_mass(sun_zenith_deg, view_zenith_deg):
    """1/cos of the sun zenith plus 1/cos of the view zenith: how many times the light crosses the air, slanted."""
    return 1 / math.cos(math.radians(sun_zenith_deg)) + 1 / math.cos(math.radians(view_zenith_deg))


def optical_depths(cross_sections, model_layers, columns, height_m, spread="plume"):
    """
    For ground at this height: the optical depth of the whole air above it, and the extra
    optical depth per mol/m2 of methane, for each band. With spread "plume" the extra methane
    is spread over the lowest PLUME_DEPTH_M by air, as for a plume. With spread "column" it is
    spread like the background methane over the whole column above the ground, as when the
    methane column is doubled. cross_sections[gas][band] holds one row per layer, in cm2 per
    molecule.
    """
    if not any(abs(layer["bottom_m"] - height_m) < 1e-6 for layer in model_layers):
        raise TableError(f"no layer starts at the ground height {height_m} m")
    above = numpy.array([layer["bottom_m"] >= height_m - 1e-6 for layer in model_layers])
    plume = above & numpy.array([layer["bottom_m"] < height_m + PLUME_DEPTH_M - 1e-6 for layer in model_layers])
    if not plume.any():
        raise TableError(f"no layer starts at the ground height {height_m} m")
    air = numpy.array([layer["air_mol_m2"] for layer in model_layers])
    if spread == "column":
        plume = above
        share = numpy.where(above, columns["CH4"], 0.0) / columns["CH4"][above].sum()
    elif spread == "plume":
        share = numpy.where(plume, air, 0.0) / air[plume].sum()
    else:
        raise ValueError(f"unknown spread {spread}")
    per_mol = AVOGADRO * 1e-4  # mol/m2 to molecules/cm2
    depths = {}
    for band in WINDOWS:
        background = sum(
            (columns[gas][above, None] * per_mol * cross_sections[gas][band][above]).sum(axis=0) for gas in columns
        )
        extra = (share[plume, None] * per_mol * cross_sections["CH4"][band][plume]).sum(axis=0)
        depths[band] = (background, extra)
    return depths


def band_fraction(depths, weights, amf, amount, band):
    """How much one band's light changes, as a fraction, when amount mol/m2 of methane is added."""
    background, extra = depths[band]
    clear = numpy.exp(-amf * background)
    with_gas = clear * numpy.exp(-amf * amount * extra)
    return (weights[band] * with_gas).sum() / (weights[band] * clear).sum() - 1


def band_change(depths, weights, amf, amount):
    """
    How much the band 12 to band 11 ratio changes when amount mol/m2 of methane is added,
    as a fraction: (S12 with / S12 without) / (S11 with / S11 without) - 1, where S is the
    light that reaches the satellite, weighted by the band's response. The ground is taken as
    equally bright across each band, so its brightness cancels.
    """
    ratio = []
    for band in ("B12", "B11"):
        background, extra = depths[band]
        clear = numpy.exp(-amf * background)
        with_gas = clear * numpy.exp(-amf * amount * extra)
        ratio.append((weights[band] * with_gas).sum() / (weights[band] * clear).sum())
    return ratio[0] / ratio[1] - 1


def build_table(cross_sections, responses, heights=HEIGHTS_M, air_masses=AIR_MASSES, amounts=AMOUNTS, model_layers=None, columns=None):
    """
    The table: for each satellite, the change of the band ratio (a fraction) for each ground
    height, air mass factor and amount of methane. responses maps a satellite to its bands'
    (wavelengths, response).
    """
    model_layers = model_layers or layers()
    columns = columns or gas_columns(model_layers)
    nu = {band: wavenumbers(band) for band in WINDOWS}
    weights = {
        platform: {band: band_weights(nu[band], *bands[band]) for band in WINDOWS}
        for platform, bands in responses.items()
    }
    changes = {platform: numpy.zeros((len(heights), len(air_masses), len(amounts))) for platform in responses}
    for h_index, height in enumerate(heights):
        depths = optical_depths(cross_sections, model_layers, columns, height)
        for a_index, amf in enumerate(air_masses):
            # The same sums as band_change, worked out once for all satellites.
            clear = {band: numpy.exp(-amf * depths[band][0]) for band in WINDOWS}
            clear_sum = {platform: {band: (weights[platform][band] * clear[band]).sum() for band in WINDOWS} for platform in responses}
            for d_index, amount in enumerate(amounts):
                with_gas = {band: clear[band] * numpy.exp(-amf * amount * depths[band][1]) for band in WINDOWS}
                for platform in responses:
                    kept = {band: (weights[platform][band] * with_gas[band]).sum() / clear_sum[platform][band] for band in WINDOWS}
                    changes[platform][h_index, a_index, d_index] = kept["B12"] / kept["B11"] - 1
    return {
        "heights_m": numpy.array(heights, dtype=float),
        "air_masses": numpy.array(air_masses, dtype=float),
        "amounts_mol_m2": numpy.array(amounts, dtype=float),
        "changes": changes,
    }


def varon_check(cross_sections, responses, model_layers=None, columns=None):
    """
    Varon et al.'s case: sea level, sun 40 degrees from overhead, view straight down, the
    methane column doubled (0.65 mol/m2 more). Their words are "a doubling of the methane
    column", so the extra methane is spread like the background over the whole column (D-065).
    For each satellite: band 12 alone, band 11 alone and the band 12 to band 11 change, with
    their band windows and with ESA's response, both for the doubled column and for the same
    amount in the lowest 500 m. It passes when, with their band windows and the doubled
    column, both band 12 alone and the change are within VARON_TOLERANCE of theirs.
    """
    model_layers = model_layers or layers()
    columns = columns or gas_columns(model_layers)
    depths = {spread: optical_depths(cross_sections, model_layers, columns, 0.0, spread) for spread in ("column", "plume")}
    amf = air_mass(VARON_SUN_ZENITH, 0.0)
    nu = {band: wavenumbers(band) for band in WINDOWS}
    rows = []
    for platform in sorted(set(responses) | set(VARON_BOXES)):
        row = {
            "platform": platform,
            "varon": VARON_RESULT.get(platform),
            "varon_band_12": VARON_BAND_12.get(platform),
            "passed": None,
        }
        shapes = {}
        if platform in VARON_BOXES:
            shapes["boxes"] = {band: band_weights(nu[band], *box_response(*VARON_BOXES[platform][band])) for band in WINDOWS}
        if platform in responses:
            shapes["esa"] = {band: band_weights(nu[band], *responses[platform][band]) for band in WINDOWS}
        for shape, weights in shapes.items():
            for spread, found in depths.items():
                key = f"{shape}_{spread}"
                row[key] = {
                    "band_12": round(float(band_fraction(found, weights, amf, VARON_AMOUNT, "B12")), 5),
                    "band_11": round(float(band_fraction(found, weights, amf, VARON_AMOUNT, "B11")), 5),
                    "change": round(float(band_change(found, weights, amf, VARON_AMOUNT)), 5),
                }
        if "boxes" in shapes:
            ours = row["boxes_column"]
            near_change = abs(ours["change"] / row["varon"] - 1) <= VARON_TOLERANCE
            near_band_12 = abs(ours["band_12"] / row["varon_band_12"] - 1) <= VARON_TOLERANCE
            row["passed"] = bool(near_change and near_band_12)
        rows.append(row)
    return rows


def fetch_lines(hapi, folder):
    """
    Download from HITRAN, through HAPI, the lines of every isotopologue of each gas in each
    band window plus FETCH_MARGIN, into folder. Returns the number of lines of each table.
    """
    pathlib.Path(folder).mkdir(parents=True, exist_ok=True)  # HAPI makes only the last folder
    hapi.db_begin(str(folder))
    counts = {}
    for gas, molecule in GASES.items():
        ids = sorted(value[0] for (number, _), value in hapi.ISO.items() if number == molecule)
        for band, (low, high) in WINDOWS.items():
            table = f"{gas}_{band}"
            hapi.fetch_by_ids(table, ids, low - FETCH_MARGIN, high + FETCH_MARGIN)
            counts[table] = len(hapi.getColumn(table, "nu"))
    return counts


def compute_cross_sections(hapi, model_layers=None, say=print):
    """
    The cross section of each gas in each band for each layer, in cm2 per molecule, from the
    lines fetched before, with HAPI's Voigt profile at the layer's pressure and temperature.
    """
    model_layers = model_layers or layers()
    found = {gas: {} for gas in GASES}
    for gas in GASES:
        for band in WINDOWS:
            nu = wavenumbers(band)
            rows = numpy.zeros((len(model_layers), nu.size), dtype=numpy.float32)
            for number, layer in enumerate(model_layers):
                _, values = hapi.absorptionCoefficient_Voigt(
                    SourceTables=f"{gas}_{band}",
                    Environment={"p": layer["pressure_atm"], "T": layer["temperature_k"]},
                    WavenumberGrid=nu,
                    HITRAN_units=True,
                )
                if not len(values) == nu.size:
                    raise TableError(f"HAPI gave {len(values)} values for {gas} {band}, not {nu.size}")
                rows[number] = values
            found[gas][band] = rows
            say(f"  {gas} {band}: {len(model_layers)} layers done")
    return found


def save_cross_sections(path, settings, cross_sections):
    """Keep the cross sections, so that the table can be built again without HAPI's long sums."""
    arrays = {f"{gas}__{band}": rows for gas, bands in cross_sections.items() for band, rows in bands.items()}
    numpy.savez(path, settings=numpy.array(settings), **arrays)


def load_cross_sections(path, settings):
    """The kept cross sections, or None when there are none or they were made with other lines or layers."""
    if not pathlib.Path(path).exists():
        return None
    with numpy.load(path) as saved:
        same = str(saved["settings"]) == settings
        if not same:
            return None
        found = {gas: {} for gas in GASES}
        for key in saved.files:
            if "__" in key:
                gas, band = key.split("__", 1)
                found[gas][band] = saved[key]
    return found


def save_table(folder, table, meta):
    """Save the table as methane_table.npz with its record methane_table.json beside it."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {key: table[key] for key in ("heights_m", "air_masses", "amounts_mol_m2")}
    for platform, values in table["changes"].items():
        arrays[f"changes__{platform}"] = values
    numpy.savez(folder / "methane_table.npz", **arrays)
    (folder / "methane_table.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")


def load_table(folder):
    """The table saved by save_table, or TableError when it is missing."""
    path = pathlib.Path(folder) / "methane_table.npz"
    if not path.exists():
        raise TableError(f"no methane table at {path}: build it with fluxara-check methane-table")
    with numpy.load(path) as saved:
        table = {key: saved[key] for key in ("heights_m", "air_masses", "amounts_mol_m2")}
        table["changes"] = {key.split("__", 1)[1]: saved[key] for key in saved.files if key.startswith("changes__")}
    return table


def interpolate(axis, value):
    """The two grid points around value and the weight of the upper one. None outside the axis."""
    if value < axis[0] - 1e-9 or value > axis[-1] + 1e-9:
        return None
    upper = int(numpy.clip(numpy.searchsorted(axis, value), 1, axis.size - 1))
    weight = (value - axis[upper - 1]) / (axis[upper] - axis[upper - 1])
    return upper - 1, upper, float(numpy.clip(weight, 0.0, 1.0))


def methane_amount(change, platform, height_m, amf, table):
    """
    The methane in mol/m2 that would make this change of the band ratio (a number or an
    array), for a satellite, ground height and air mass factor. A change above zero (band 12
    brighter) gives a negative amount from the slope at zero, so that noise averages out. A
    change darker than the table reaches, or a height or air mass factor outside it, gives NaN.
    """
    if platform not in table["changes"]:
        raise TableError(f"the methane table has no {platform}")
    at_height = interpolate(table["heights_m"], height_m)
    at_air = interpolate(table["air_masses"], amf)
    change = numpy.asarray(change, dtype=float)
    if at_height is None or at_air is None:
        return numpy.full(change.shape, numpy.nan)
    values = table["changes"][platform]
    h0, h1, wh = at_height
    a0, a1, wa = at_air
    curve = (
        (1 - wh) * (1 - wa) * values[h0, a0] + (1 - wh) * wa * values[h0, a1]
        + wh * (1 - wa) * values[h1, a0] + wh * wa * values[h1, a1]
    )
    amounts = table["amounts_mol_m2"]
    found = numpy.interp(change, curve[::-1], amounts[::-1], left=numpy.nan, right=numpy.nan)
    slope = (curve[1] - curve[0]) / (amounts[1] - amounts[0])
    found = numpy.where(change > curve[0], (change - curve[0]) / slope, found)
    return found


def pixel_kg(amount_mol_m2, pixel_m=20.0):
    """The kilograms of methane in one pixel for an amount in mol/m2."""
    return numpy.asarray(amount_mol_m2, dtype=float) * pixel_m ** 2 * METHANE_KG_PER_MOL


def responses_from_files(paths):
    """The spectral responses of the satellites, read from product metadata files, with each file's sha256."""
    import hashlib

    responses, sources = {}, {}
    for path in paths:
        data = pathlib.Path(path).read_bytes()
        found = read_spectral_response(data)
        responses[found["platform"]] = {band: found[band] for band in ("B11", "B12")}
        sources[found["platform"]] = {"file": str(path), "sha256": hashlib.sha256(data).hexdigest()}
    return responses, sources


def build(hapi, product_metadata, out_dir, say=print, clock=None):
    """
    Build the methane table on this computer: fetch HITRAN lines, work out the cross sections,
    check against Varon et al. 2021 and save. Returns the check rows.
    """
    clock = clock or (lambda: datetime.now(UTC))
    out_dir = pathlib.Path(out_dir)
    responses, sources = responses_from_files(product_metadata)
    say(f"Spectral responses read for: {', '.join(sorted(responses))}")
    started = clock()
    say("Fetching HITRAN lines ...")
    counts = fetch_lines(hapi, out_dir / "hitran")
    for table, count in counts.items():
        say(f"  {table}: {count} lines")
    model_layers = layers()
    cache = out_dir / "cross_sections.npz"
    settings = json.dumps({"lines": counts, "edges": LAYER_EDGES_M, "windows": WINDOWS, "step": STEP_CM}, sort_keys=True)
    cross_sections = load_cross_sections(cache, settings)
    if cross_sections is None:
        say(f"Working out cross sections for {len(model_layers)} layers ...")
        cross_sections = compute_cross_sections(hapi, model_layers, say)
        save_cross_sections(cache, settings, cross_sections)
    else:
        say(f"Cross sections read from {cache}, made earlier with the same lines and layers")
    say("Building the table ...")
    table = build_table(cross_sections, responses, model_layers=model_layers)
    rows = varon_check(cross_sections, responses, model_layers=model_layers)
    meta = {
        "built_at": started.isoformat(),
        "hapi_version": getattr(hapi, "HAPI_VERSION", None),
        "hitran_lines": counts,
        "hitran_source": "hitran.org through HAPI fetch_by_ids, all isotopologues, on the date above",
        "spectral_responses": sources,
        "layers": len(model_layers),
        "methane_ppb": METHANE_PPB,
        "carbon_dioxide_ppm": CARBON_DIOXIDE_PPM,
        "water_kg_m2": WATER_KG_M2,
        "plume_depth_m": PLUME_DEPTH_M,
        "step_cm": STEP_CM,
        "windows_cm": WINDOWS,
        "varon_check": rows,
    }
    save_table(out_dir, table, meta)
    return rows


def check_lines(rows):
    """The check against Varon et al. 2021 as lines to print, and whether every satellite with values of theirs passed."""
    lines = [
        f"Check against Varon et al. 2021 (sea level, sun at {VARON_SUN_ZENITH:g} degrees, view straight down, +{VARON_AMOUNT} mol/m2):",
        "  columns: band 12 alone / band 11 alone / band 12 against band 11",
    ]
    passed = True

    def show(values):
        return f"{values['band_12']} / {values['band_11']} / {values['change']}"

    for row in rows:
        lines.append(f"  {row['platform']}:")
        if row["varon"] is not None:
            lines.append(f"    theirs, column doubled:                  {row['varon_band_12']} / not given / {row['varon']}")
        for key, label in (
            ("boxes_column", "ours, their band windows, column doubled"),
            ("boxes_plume", "ours, their band windows, lowest 500 m"),
            ("esa_column", "ours, ESA's response, column doubled"),
            ("esa_plume", "ours, ESA's response, lowest 500 m"),
        ):
            if key in row:
                lines.append(f"    {label + ':':41} {show(row[key])}")
        if row["varon"] is None:
            lines.append("    no published value to check against")
        else:
            verdict = "within" if row["passed"] else "NOT within"
            lines.append(f"    band 12 alone and the change with their band windows, column doubled: {verdict} {VARON_TOLERANCE:.0%} of theirs")
            passed = passed and bool(row["passed"])
    lines.append("PASSED" if passed else "FAILED: the table must not be used")
    return lines, passed
