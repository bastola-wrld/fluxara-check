"""Tests for turning a darkening into methane. No HITRAN here: cross sections are made up so the answer is known."""
import math
import sys
from typing import ClassVar

import numpy
import pytest

from fluxara_check import cli, methane

PER_MOL = methane.AVOGADRO * 1e-4


def product_xml(platform="Sentinel-2A", b11=(1539, 144), b12=(2078, 243)):
    bands = ""
    for band, band_id, (start, count) in (("B11", 11, b11), ("B12", 12, b12)):
        values = " ".join(["1"] * count)
        bands += (
            f'<Spectral_Information bandId="{band_id}" physicalBand="{band}"><RESOLUTION>20</RESOLUTION>'
            f'<Wavelength><MIN unit="nm">{start}</MIN><MAX unit="nm">{start + count - 1}</MAX></Wavelength>'
            f'<Spectral_Response><STEP unit="nm">1</STEP><VALUES>{values}</VALUES></Spectral_Response></Spectral_Information>'
        )
    return (
        '<n1:Level-1C_User_Product xmlns:n1="urn:test"><n1:General_Info><Product_Info><Datatake>'
        f"<SPACECRAFT_NAME>{platform}</SPACECRAFT_NAME></Datatake></Product_Info>"
        f"<Product_Image_Characteristics><Spectral_Information_List>{bands}</Spectral_Information_List>"
        "</Product_Image_Characteristics></n1:General_Info></n1:Level-1C_User_Product>"
    ).encode()


def tile_xml(views):
    """A tile metadata file with a 3 by 3 sun grid and the given view grids of band 12 (one per detector)."""
    def grid(rows):
        values = "".join(f"<VALUES>{' '.join(str(v) for v in row)}</VALUES>" for row in rows)
        return f"<Zenith><COL_STEP unit=\"m\">5000</COL_STEP><ROW_STEP unit=\"m\">5000</ROW_STEP><Values_List>{values}</Values_List></Zenith>"
    sun = [[50, 51, 52], [53, 54, 55], [56, 57, 58]]
    detectors = "".join(
        f'<Viewing_Incidence_Angles_Grids bandId="12" detectorId="{n}">{grid(rows)}</Viewing_Incidence_Angles_Grids>'
        for n, rows in enumerate(views, start=1)
    )
    other = f'<Viewing_Incidence_Angles_Grids bandId="11" detectorId="1">{grid([[99] * 3] * 3)}</Viewing_Incidence_Angles_Grids>'
    return (
        '<n1:Level-1C_Tile_ID xmlns:n1="urn:test"><n1:Geometric_Info><Tile_Geocoding>'
        "<Geoposition resolution=\"10\"><ULX>300000</ULX><ULY>3600000</ULY></Geoposition>"
        "<Geoposition resolution=\"20\"><ULX>300000</ULX><ULY>3600000</ULY></Geoposition></Tile_Geocoding>"
        f"<Tile_Angles><Sun_Angles_Grid>{grid(sun)}</Sun_Angles_Grid>"
        "<Mean_Sun_Angle><ZENITH_ANGLE>54</ZENITH_ANGLE></Mean_Sun_Angle>"
        f"{other}{detectors}"
        '<Mean_Viewing_Incidence_Angle_List><Mean_Viewing_Incidence_Angle bandId="12"><ZENITH_ANGLE>6.5</ZENITH_ANGLE>'
        "</Mean_Viewing_Incidence_Angle></Mean_Viewing_Incidence_Angle_List></Tile_Angles>"
        "</n1:Geometric_Info></n1:Level-1C_Tile_ID>"
    ).encode()


def flat_cross_sections(model_layers, values=None):
    """Cross sections that are the same at every wavenumber, per gas and band (zero when not given)."""
    values = values or {}
    found = {}
    for gas in methane.GASES:
        found[gas] = {}
        for band in methane.WINDOWS:
            size = methane.wavenumbers(band).size
            found[gas][band] = numpy.full((len(model_layers), size), values.get((gas, band), 0.0))
    return found


def responses():
    return {
        "sentinel-2a": {"B11": (numpy.arange(1539.0, 1683.0), numpy.ones(144)), "B12": (numpy.arange(2078.0, 2321.0), numpy.ones(243))},
    }


GREY = 3.0e-22  # cm2 per molecule


def grey_change(amf, amount):
    return math.exp(-amf * amount * GREY * PER_MOL) - 1


def test_standard_atmosphere_matches_the_published_table():
    assert methane.standard_atmosphere(0.0) == (101325.0, 288.15)
    pressure, temperature = methane.standard_atmosphere(11000.0)
    assert pressure == pytest.approx(22632.06, rel=1e-4) and temperature == pytest.approx(216.65)
    assert methane.standard_atmosphere(20000.0)[0] == pytest.approx(5474.89, rel=1e-4)
    assert methane.standard_atmosphere(32000.0)[0] == pytest.approx(868.02, rel=1e-3)
    with pytest.raises(ValueError):
        methane.standard_atmosphere(-1.0)


def test_height_from_pressure_goes_back_and_stays_in_range():
    for height in (0.0, 412.0, 2105.0, 2999.0):
        assert methane.height_from_pressure(methane.standard_atmosphere(height)[0]) == pytest.approx(height, abs=0.01)
    assert methane.height_from_pressure(103000.0) == 0.0
    assert math.isnan(methane.height_from_pressure(1000.0))


def test_layers_hold_all_the_air_and_gases_have_the_set_amounts():
    model_layers = methane.layers()
    assert len(model_layers) == len(methane.LAYER_EDGES_M) - 1 == 34
    total = (101325.0 - methane.standard_atmosphere(60000.0)[0]) / (methane.GRAVITY * methane.AIR_KG_PER_MOL)
    assert sum(layer["air_mol_m2"] for layer in model_layers) == pytest.approx(total)
    assert model_layers[0]["pressure_atm"] < 1 and model_layers[0]["temperature_k"] < 288.15
    columns = methane.gas_columns(model_layers)
    assert columns["H2O"].sum() * methane.WATER_KG_PER_MOL == pytest.approx(methane.WATER_KG_M2)
    assert columns["H2O"][0] > columns["H2O"][12] > columns["H2O"][20]
    air = numpy.array([layer["air_mol_m2"] for layer in model_layers])
    assert columns["CH4"] / air == pytest.approx(1875e-9)
    assert columns["CO2"].sum() == pytest.approx(air.sum() * 410e-6)


def test_band_weights_add_up_to_the_band_width():
    nu = methane.wavenumbers("B12")
    assert nu[0] == 4250.0 and nu[-1] == 4900.0 and nu.size == 65001
    weights = methane.band_weights(nu, *methane.box_response(2100.0, 2200.0))
    assert weights.sum() * methane.STEP_CM == pytest.approx(100.0, rel=1e-3)
    assert weights[1e7 / nu > 2201].max() == 0.0 and weights[1e7 / nu < 2099].max() == 0.0


def test_spectral_response_is_read_from_product_metadata():
    found = methane.read_spectral_response(product_xml("Sentinel-2C", b12=(2066, 247)))
    assert found["platform"] == "sentinel-2c"
    wavelengths, values = found["B12"]
    assert wavelengths[0] == 2066 and wavelengths[-1] == 2312 and values.size == 247
    with pytest.raises(methane.TableError):
        methane.read_spectral_response(product_xml().replace(b'physicalBand="B12"', b'physicalBand="B10"'))
    with pytest.raises(methane.TableError):
        methane.read_spectral_response(b"<broken")


def test_angles_join_the_detectors_at_the_nearest_grid_point():
    nan = "NaN"
    first = [[5, 6, nan], [5, 6, nan], [5, nan, nan]]
    second = [[nan, 7, 9], [nan, 8, 9], [nan, nan, 9]]
    data = tile_xml([first, second])
    # at the corner: only the first detector
    assert methane.read_angles(data, 300000, 3600000) == (50.0, 5.0)
    # one point east and one south, a seam: both detectors, joined
    assert methane.read_angles(data, 305000, 3595000) == (54.0, 7.0)
    # 2.4 km is nearest to the corner, 2.6 km to the next point
    assert methane.read_angles(data, 302400, 3600000)[0] == 50.0
    assert methane.read_angles(data, 302600, 3600000)[0] == 51.0
    # no detector at this point: the mean view angle of band 12
    assert methane.read_angles(data, 305000, 3590000) == (57.0, 6.5)
    with pytest.raises(methane.TableError):
        methane.read_angles(data, 320000, 3600000)
    with pytest.raises(methane.TableError):
        methane.read_angles(tile_xml([]), 300000, 3600000)


def test_air_mass_factor():
    assert methane.air_mass(0.0, 0.0) == pytest.approx(2.0)
    assert methane.air_mass(60.0, 0.0) == pytest.approx(3.0)
    assert methane.air_mass(40.0, 0.0) == pytest.approx(2.3054, abs=1e-4)


def test_a_grey_absorber_gives_the_exact_answer_everywhere():
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers, {("CH4", "B12"): GREY, ("H2O", "B11"): 1e-24, ("CO2", "B12"): 1e-26})
    table = methane.build_table(cross, responses(), heights=(0.0, 1500.0), air_masses=(2.0, 3.5), amounts=(0.0, 0.65, 4.0))
    values = table["changes"]["sentinel-2a"]
    assert values.shape == (2, 2, 3)
    for a_index, amf in enumerate((2.0, 3.5)):
        for d_index, amount in enumerate((0.0, 0.65, 4.0)):
            assert values[0, a_index, d_index] == pytest.approx(grey_change(amf, amount), rel=1e-9, abs=1e-12)
            assert values[1, a_index, d_index] == pytest.approx(grey_change(amf, amount), rel=1e-9, abs=1e-12)


def test_the_fast_table_agrees_with_band_change():
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers)
    nu = methane.wavenumbers("B12")
    for number in range(len(model_layers)):
        cross["CH4"]["B12"][number] = 1e-21 * (1 + numpy.sin(nu / 3.0)) / (1 + number)
        cross["H2O"]["B12"][number] = 5e-25 * (1 + numpy.cos(nu / 7.0))
    cross["CH4"]["B11"][:] = 2e-23
    table = methane.build_table(cross, responses(), heights=(250.0,), air_masses=(2.75,), amounts=(1.5,))
    depths = methane.optical_depths(cross, model_layers, methane.gas_columns(model_layers), 250.0)
    weights = {band: methane.band_weights(methane.wavenumbers(band), *responses()["sentinel-2a"][band]) for band in methane.WINDOWS}
    expected = methane.band_change(depths, weights, 2.75, 1.5)
    assert table["changes"]["sentinel-2a"][0, 0, 0] == pytest.approx(expected, rel=1e-12)
    assert -0.5 < expected < 0


def test_the_plume_is_put_in_the_lowest_500_m_above_the_ground():
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers)
    cross["CH4"]["B12"][2] = GREY  # only the layer from 500 to 750 m absorbs
    columns = methane.gas_columns(model_layers)
    at_sea = methane.optical_depths(cross, model_layers, columns, 0.0)["B12"][1]
    at_250 = methane.optical_depths(cross, model_layers, columns, 250.0)["B12"][1]
    at_500 = methane.optical_depths(cross, model_layers, columns, 500.0)["B12"][1]
    assert at_sea.max() == 0.0
    air = [layer["air_mol_m2"] for layer in model_layers]
    assert at_250[0] == pytest.approx(GREY * PER_MOL * air[2] / (air[1] + air[2]))
    assert at_500[0] == pytest.approx(GREY * PER_MOL * air[2] / (air[2] + air[3]))
    top = methane.optical_depths(flat_cross_sections(model_layers, {("CH4", "B12"): GREY}), model_layers, columns, 3000.0)
    assert top["B12"][1][0] == pytest.approx(GREY * PER_MOL)  # one layer, 3000 to 3500 m
    with pytest.raises(methane.TableError):
        methane.optical_depths(cross, model_layers, columns, 125.0)


def grey_table():
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers, {("CH4", "B12"): GREY})
    return methane.build_table(cross, responses(), heights=(0.0, 1000.0), air_masses=(2.0, 3.0, 4.0))


def test_methane_amount_turns_a_change_back_into_the_amount():
    table = grey_table()
    amounts = numpy.array([0.0, 0.07, 0.65, 2.5, 9.0])
    changes = numpy.array([grey_change(3.0, amount) for amount in amounts])
    found = methane.methane_amount(changes, "sentinel-2a", 500.0, 3.0, table)
    assert found == pytest.approx(amounts, rel=0.02, abs=0.002)
    # between grid air masses the answer moves smoothly
    middle = methane.methane_amount(grey_change(2.5, 1.0), "sentinel-2a", 0.0, 2.5, table)
    assert 0.95 < float(middle) < 1.1


def test_methane_amount_edges():
    table = grey_table()
    slope = grey_change(3.0, 0.05) / 0.05
    assert float(methane.methane_amount(0.01, "sentinel-2a", 0.0, 3.0, table)) == pytest.approx(0.01 / slope, rel=0.02)
    assert math.isnan(float(methane.methane_amount(grey_change(3.0, 20.0), "sentinel-2a", 0.0, 3.0, table)))
    assert math.isnan(float(methane.methane_amount(-0.03, "sentinel-2a", 0.0, 4.5, table)))
    assert math.isnan(float(methane.methane_amount(-0.03, "sentinel-2a", 1500.0, 3.0, table)))
    with pytest.raises(methane.TableError):
        methane.methane_amount(-0.03, "sentinel-2b", 0.0, 3.0, table)


def test_pixel_kg():
    assert float(methane.pixel_kg(0.65)) == pytest.approx(0.65 * 400 * 0.01604)
    assert float(methane.pixel_kg(1.0, pixel_m=10.0)) == pytest.approx(1.604)


def test_table_is_saved_and_loaded(tmp_path):
    table = grey_table()
    methane.save_table(tmp_path, table, {"note": "test"})
    loaded = methane.load_table(tmp_path)
    assert list(loaded["changes"]) == ["sentinel-2a"]
    assert numpy.array_equal(loaded["changes"]["sentinel-2a"], table["changes"]["sentinel-2a"])
    assert numpy.array_equal(loaded["air_masses"], table["air_masses"])
    with pytest.raises(methane.TableError):
        methane.load_table(tmp_path / "none")


def test_varon_check_and_its_lines():
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers, {("CH4", "B12"): GREY})
    rows = methane.varon_check(cross, responses())
    by_platform = {row["platform"]: row for row in rows}
    expected = grey_change(methane.air_mass(40.0, 0.0), 0.65)
    two_a = by_platform["sentinel-2a"]
    for key in ("boxes_column", "boxes_plume", "esa_column", "esa_plume"):
        assert two_a[key]["band_12"] == pytest.approx(expected, abs=1e-5)
        assert two_a[key]["band_11"] == 0.0
        assert two_a[key]["change"] == pytest.approx(expected, abs=1e-5)
    assert "esa_column" not in by_platform["sentinel-2b"]
    # a grey absorber makes band 12 alone and the change the same, so it cannot match Varon et al.
    assert two_a["passed"] is False and by_platform["sentinel-2b"]["passed"] is False
    lines, passed = methane.check_lines(rows)
    assert passed is False and lines[-1].startswith("FAILED")
    assert any("NOT within" in line for line in lines)
    assert any("theirs, column doubled:" in line and "-0.035 / not given / -0.029" in line for line in lines)
    sea_c = {"platform": "sentinel-2c", "varon": None, "varon_band_12": None, "passed": None, "esa_column": two_a["esa_column"], "esa_plume": two_a["esa_plume"]}
    lines, passed = methane.check_lines([sea_c])
    assert passed is True and lines[-1] == "PASSED"
    assert any("no published value" in line for line in lines)


def test_varon_check_passes_only_when_band_12_and_the_change_both_match(monkeypatch):
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers, {("CH4", "B12"): GREY})
    grey = grey_change(methane.air_mass(40.0, 0.0), 0.65)
    monkeypatch.setattr(methane, "VARON_RESULT", {"sentinel-2a": grey, "sentinel-2b": grey})
    monkeypatch.setattr(methane, "VARON_BAND_12", {"sentinel-2a": grey * 1.1, "sentinel-2b": grey})
    rows = {row["platform"]: row for row in methane.varon_check(cross, responses())}
    assert rows["sentinel-2a"]["passed"] is True  # 10 percent off is within 15
    monkeypatch.setattr(methane, "VARON_BAND_12", {"sentinel-2a": grey * 1.2, "sentinel-2b": grey})
    rows = {row["platform"]: row for row in methane.varon_check(cross, responses())}
    assert rows["sentinel-2a"]["passed"] is False and rows["sentinel-2b"]["passed"] is True


def test_the_check_uses_the_doubled_column_not_the_plume(monkeypatch):
    model_layers = methane.layers()
    cross = flat_cross_sections(model_layers)
    cross["CH4"]["B12"][:2] = GREY  # only the lowest 500 m absorbs, so a plume there absorbs more than a doubled column
    rows = {row["platform"]: row for row in methane.varon_check(cross, responses())}
    column, plume = rows["sentinel-2a"]["boxes_column"], rows["sentinel-2a"]["boxes_plume"]
    assert plume["change"] < column["change"] < 0
    monkeypatch.setattr(methane, "VARON_RESULT", {"sentinel-2a": column["change"], "sentinel-2b": -0.022})
    monkeypatch.setattr(methane, "VARON_BAND_12", {"sentinel-2a": column["band_12"], "sentinel-2b": -0.027})
    assert {row["platform"]: row for row in methane.varon_check(cross, responses())}["sentinel-2a"]["passed"] is True
    monkeypatch.setattr(methane, "VARON_RESULT", {"sentinel-2a": plume["change"], "sentinel-2b": -0.022})
    monkeypatch.setattr(methane, "VARON_BAND_12", {"sentinel-2a": plume["band_12"], "sentinel-2b": -0.027})
    assert {row["platform"]: row for row in methane.varon_check(cross, responses())}["sentinel-2a"]["passed"] is False


def test_a_doubled_column_spreads_the_methane_like_the_background():
    model_layers = methane.layers()
    columns = methane.gas_columns(model_layers)
    cross = flat_cross_sections(model_layers)
    cross["CH4"]["B12"][30] = GREY  # only a high layer absorbs
    plume = methane.optical_depths(cross, model_layers, columns, 0.0, "plume")["B12"][1]
    column = methane.optical_depths(cross, model_layers, columns, 0.0, "column")["B12"][1]
    assert plume.max() == 0.0
    assert column[0] == pytest.approx(GREY * PER_MOL * columns["CH4"][30] / columns["CH4"].sum())
    above_1000 = methane.optical_depths(cross, model_layers, columns, 1000.0, "column")["B12"][1]
    assert above_1000[0] == pytest.approx(GREY * PER_MOL * columns["CH4"][30] / columns["CH4"][4:].sum())
    with pytest.raises(ValueError):
        methane.optical_depths(cross, model_layers, columns, 0.0, "everywhere")


class FakeHapi:
    """Stands in for HAPI: lines are counted, and every cross section is GREY for methane in band 12 and 0 otherwise."""

    HAPI_VERSION = "fake"
    ISO: ClassVar[dict] = {(1, 1): [1], (1, 2): [2], (2, 1): [7], (6, 1): [32], (6, 2): [33], (5, 1): [26]}

    def __init__(self, short=False):
        self.fetched = []
        self.calls = 0
        self.short = short

    def db_begin(self, folder):
        self.folder = folder

    def fetch_by_ids(self, table, ids, low, high):
        self.fetched.append((table, tuple(ids), low, high))

    def getColumn(self, table, column):
        return [0] * 10

    def absorptionCoefficient_Voigt(self, SourceTables, Environment, WavenumberGrid, HITRAN_units):
        assert HITRAN_units is True and 0 < Environment["p"] <= 1 and 150 < Environment["T"] < 300
        self.calls += 1
        size = len(WavenumberGrid) - (1 if self.short else 0)
        value = GREY if SourceTables == "CH4_B12" else 0.0
        return WavenumberGrid, numpy.full(size, value)


def test_lines_are_fetched_for_every_isotopologue_with_a_margin(tmp_path):
    hapi = FakeHapi()
    counts = methane.fetch_lines(hapi, tmp_path / "methane" / "hitran")
    assert (tmp_path / "methane" / "hitran").is_dir()  # HAPI itself makes only the last folder
    assert counts == {f"{gas}_{band}": 10 for gas in methane.GASES for band in methane.WINDOWS}
    fetched = {table: (ids, low, high) for table, ids, low, high in hapi.fetched}
    assert fetched["CH4_B12"] == ((32, 33), 4200.0, 4950.0)
    assert fetched["H2O_B11"] == ((1, 2), 5850.0, 6600.0)
    assert fetched["CO2_B11"][0] == (7,)


def test_cross_sections_must_have_the_grid_length():
    with pytest.raises(methane.TableError):
        methane.compute_cross_sections(FakeHapi(short=True), methane.layers()[:2], say=lambda line: None)


def test_the_command_builds_saves_and_checks(tmp_path, monkeypatch):
    files = []
    for name, platform in (("a.xml", "Sentinel-2A"), ("c.xml", "Sentinel-2C")):
        path = tmp_path / name
        path.write_bytes(product_xml(platform))
        files.append(str(path))
    out = tmp_path / "out"
    printed = []

    class Screen:
        def write(self, text):
            printed.append(text)

        def flush(self):
            pass

    hapi = FakeHapi()
    code = cli.run_methane_table(files, out, Screen(), hapi=hapi)
    text = "".join(printed)
    assert code == 1 and "FAILED" in text  # the grey stand in cannot match both satellites
    assert hapi.calls == 34 * 6
    table = methane.load_table(out)
    assert sorted(table["changes"]) == ["sentinel-2a", "sentinel-2c"]
    assert table["changes"]["sentinel-2a"].shape == (13, 13, 15)
    record = (out / "methane_table.json").read_text()
    assert '"varon_check"' in record and '"sha256"' in record and "fake" in record

    assert (out / "cross_sections.npz").exists()

    grey = grey_change(methane.air_mass(40.0, 0.0), 0.65)
    monkeypatch.setattr(methane, "VARON_RESULT", {"sentinel-2a": round(grey, 4), "sentinel-2b": round(grey, 4)})
    monkeypatch.setattr(methane, "VARON_BAND_12", {"sentinel-2a": round(grey, 4), "sentinel-2b": round(grey, 4)})
    printed.clear()
    again = FakeHapi()
    assert cli.run_methane_table(files, out, Screen(), hapi=again) == 0
    assert "PASSED" in "".join(printed)
    assert again.calls == 0 and "Cross sections read from" in "".join(printed)  # kept from the first run

    class MoreLines(FakeHapi):
        def getColumn(self, table, column):
            return [0] * 11

    other = MoreLines()
    printed.clear()
    cli.run_methane_table(files, out, Screen(), hapi=other)
    assert other.calls == 34 * 6  # other lines: worked out again


def test_the_command_says_when_hapi_is_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "hapi", None)
    path = tmp_path / "a.xml"
    path.write_bytes(product_xml())
    assert cli.main(["methane-table", "--product-metadata", str(path), "--out", str(tmp_path / "out")]) == 2
    assert "uv run --with hitran-api" in capsys.readouterr().err


def test_the_command_reports_a_broken_metadata_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "hapi", FakeHapi())
    path = tmp_path / "a.xml"
    path.write_bytes(b"<not xml")
    assert cli.main(["methane-table", "--product-metadata", str(path)]) == 2
    assert "Cannot build the methane table" in capsys.readouterr().err
