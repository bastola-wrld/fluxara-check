"""
Tests for the geometry. The expected distances come from the great circle formula below,
which shares no code with the functions under test.
"""
import math

import pytest
from fakes import load_fixture

from fluxara_check.geometry import (
    KM_PER_DEGREE,
    distance_to_outline_km,
    search_box,
    to_local_km,
    wrap_longitude,
)

EARTH_RADIUS_KM = 6371.0088


def great_circle_km(lat1, lon1, lat2, lon2):
    """Distance over the globe between two points (haversine formula)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    half_dphi = (phi2 - phi1) / 2
    half_dlambda = math.radians(lon2 - lon1) / 2
    a = math.sin(half_dphi) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(half_dlambda) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def point_at(lat, lon, bearing_deg, distance_km):
    """The point reached from (lat, lon) after distance_km in a compass direction."""
    phi, lam = math.radians(lat), math.radians(lon)
    theta, delta = math.radians(bearing_deg), distance_km / EARTH_RADIUS_KM
    phi2 = math.asin(math.sin(phi) * math.cos(delta) + math.cos(phi) * math.sin(delta) * math.cos(theta))
    lam2 = lam + math.atan2(
        math.sin(theta) * math.sin(delta) * math.cos(phi),
        math.cos(delta) - math.sin(phi) * math.sin(phi2),
    )
    return math.degrees(phi2), wrap_longitude(math.degrees(lam2))


def slow_distance_km(lat, lon, outline, steps=200):
    """Nearest point of an outline, found by trying many points along every side."""
    best = math.inf
    for (lon1, lat1), (lon2, lat2) in zip(outline, outline[1:] + outline[:1], strict=True):
        for step in range(steps + 1):
            t = step / steps
            best = min(best, great_circle_km(lat, lon, lat1 + t * (lat2 - lat1), lon1 + t * (lon2 - lon1)))
    return best


def real_outline(name="emit_cmr_granules.json"):
    umm = load_fixture(name)["items"][0]["umm"]
    points = umm["SpatialExtent"]["HorizontalSpatialDomain"]["Geometry"]["GPolygons"][0]["Boundary"]["Points"]
    return [(point["Longitude"], point["Latitude"]) for point in points]


SQUARE = [(19.99, 9.99), (20.01, 9.99), (20.01, 10.01), (19.99, 10.01), (19.99, 9.99)]


def test_km_per_degree_comes_from_the_earth_radius():
    assert pytest.approx(math.pi * EARTH_RADIUS_KM / 180, abs=0.0005) == KM_PER_DEGREE


@pytest.mark.parametrize("given, expected", [
    (0.0, 0.0), (179.5, 179.5), (190.0, -170.0), (-190.0, 170.0), (360.0, 0.0), (-180.0, -180.0),
])
def test_wrap_longitude(given, expected):
    assert wrap_longitude(given) == pytest.approx(expected)


# The search box

@pytest.mark.parametrize("lat, lon, radius", [
    (0.0, 0.0, 5.0), (32.2412, -102.0489, 5.0), (-26.2411, 28.0353, 10.0), (54.0, 10.0, 50.0),
    (-53.9, -70.0, 0.1), (10.0, 179.99, 5.0), (10.0, -179.99, 20.0), (88.0, 40.0, 50.0),
    (-89.0, 0.0, 30.0),
])
def test_search_box_holds_every_point_within_the_radius(lat, lon, radius):
    west, south, east, north = search_box(lat, lon, radius)
    for bearing in range(0, 360, 5):
        edge_lat, edge_lon = point_at(lat, lon, bearing, radius)
        assert south <= edge_lat <= north
        if west <= east:
            assert west <= edge_lon <= east
        else:                                   # the box crosses the date line
            assert edge_lon >= west or edge_lon <= east


def test_search_box_is_not_much_bigger_than_needed():
    west, south, east, north = search_box(32.2412, -102.0489, 5.0)
    assert great_circle_km(south, -102.0489, north, -102.0489) == pytest.approx(10.0, rel=1e-3)
    assert great_circle_km(32.2412, west, 32.2412, east) == pytest.approx(10.0, rel=2e-3)


def test_search_box_across_the_date_line_has_west_larger_than_east():
    west, _, east, _ = search_box(10.0, 179.99, 5.0)
    assert west > east
    assert 179.9 < west < 179.99
    assert -179.99 < east < -179.9


def test_search_box_near_a_pole_takes_every_longitude():
    assert search_box(89.9, 0.0, 50.0) == (-180.0, pytest.approx(89.45033), 180.0, 90.0)


# Seen from an origin

def test_one_degree_north_and_east():
    assert to_local_km(1.0, 0.0, 0.0, 0.0) == pytest.approx((0.0, KM_PER_DEGREE))
    assert to_local_km(0.0, 1.0, 0.0, 0.0) == pytest.approx((KM_PER_DEGREE, 0.0))
    assert to_local_km(60.0, 1.0, 60.0, 0.0) == pytest.approx((KM_PER_DEGREE / 2, 0.0))


def test_east_is_measured_the_short_way_round_the_globe():
    east, north = to_local_km(0.0, -179.5, 0.0, 179.5)
    assert (east, north) == pytest.approx((KM_PER_DEGREE, 0.0))


# Distance to an outline

def test_a_place_inside_the_outline_is_at_distance_zero():
    assert distance_to_outline_km(10.0, 20.0, SQUARE) == 0.0
    assert distance_to_outline_km(10.009, 20.009, SQUARE) == 0.0


def test_distance_to_the_nearest_side():
    # 0.01 degree north of the top side
    assert distance_to_outline_km(10.02, 20.0, SQUARE) == pytest.approx(0.01 * KM_PER_DEGREE)
    assert distance_to_outline_km(10.02, 20.0, SQUARE) == pytest.approx(
        great_circle_km(10.02, 20.0, 10.01, 20.0), rel=1e-4
    )


def test_distance_to_the_nearest_corner():
    expected = great_circle_km(10.02, 20.02, 10.01, 20.01)
    assert distance_to_outline_km(10.02, 20.02, SQUARE) == pytest.approx(expected, rel=1e-4)


def test_an_outline_that_does_not_repeat_its_first_corner_gives_the_same():
    open_square = SQUARE[:-1]
    for lat, lon in [(10.0, 20.0), (10.02, 20.0), (10.02, 20.02), (9.5, 20.3)]:
        closed = distance_to_outline_km(lat, lon, SQUARE)
        assert distance_to_outline_km(lat, lon, open_square) == pytest.approx(closed)


def test_an_outline_of_one_corner_is_a_point():
    expected = great_circle_km(10.0, 20.0, 10.01, 20.01)
    assert distance_to_outline_km(10.0, 20.0, [(20.01, 10.01)]) == pytest.approx(expected, rel=1e-4)


def test_an_outline_across_the_date_line():
    square = [(179.99, -0.01), (-179.99, -0.01), (-179.99, 0.01), (179.99, 0.01), (179.99, -0.01)]
    assert distance_to_outline_km(0.0, 180.0, square) == 0.0
    assert distance_to_outline_km(0.0, -179.995, square) == 0.0
    assert distance_to_outline_km(0.02, 180.0, square) == pytest.approx(0.01 * KM_PER_DEGREE)
    assert distance_to_outline_km(0.0, -179.98, square) == pytest.approx(0.01 * KM_PER_DEGREE)


# A real plume outline from NASA

def test_the_middle_of_a_real_plume_is_inside_its_outline():
    assert distance_to_outline_km(32.2412, -102.0489, real_outline()) == 0.0
    assert distance_to_outline_km(-26.2411, 28.0353, real_outline("emit_cmr_newest.json")) == 0.0


@pytest.mark.parametrize("lat, lon", [
    (32.2412, -102.00), (32.2412, -102.10), (32.30, -102.0489), (32.20, -102.0489),
    (32.28, -102.01), (32.2475, -102.0489), (32.2412, -102.0410),
])
def test_distance_to_a_real_outline_agrees_with_the_slow_way(lat, lon):
    outline = real_outline()
    expected = slow_distance_km(lat, lon, outline)
    assert expected > 0.05
    assert distance_to_outline_km(lat, lon, outline) == pytest.approx(expected, rel=5e-3)
