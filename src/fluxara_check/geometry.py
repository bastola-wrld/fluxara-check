"""Small geometry on the globe. Good for distances up to a few tens of kilometres."""
import math

# One degree of latitude in kilometres, from a mean Earth radius of 6,371.0088 km.
KM_PER_DEGREE = 111.195


def wrap_longitude(longitude):
    """Bring any longitude back into the range from -180 to 180."""
    return (longitude + 180.0) % 360.0 - 180.0


def search_box(latitude, longitude, radius_km):
    """
    A box (west, south, east, north) that holds every point within radius_km of a place.
    The box is a little too big on purpose. Exact distances are measured afterwards.
    When the box crosses the date line, west is larger than east.
    """
    lat_margin = radius_km / KM_PER_DEGREE
    south = max(latitude - lat_margin, -90.0)
    north = min(latitude + lat_margin, 90.0)

    # A degree of longitude gets shorter towards the poles. Use the edge of the box that
    # is nearest to a pole, where it is shortest, so the box is never too narrow.
    edge = abs(latitude) + lat_margin
    if edge >= 90.0:
        return (-180.0, south, 180.0, north)    # the circle reaches a pole
    lon_margin = radius_km / (KM_PER_DEGREE * math.cos(math.radians(edge)))
    if lon_margin >= 180.0:
        return (-180.0, south, 180.0, north)
    return (wrap_longitude(longitude - lon_margin), south, wrap_longitude(longitude + lon_margin), north)


def to_local_km(latitude, longitude, origin_latitude, origin_longitude):
    """Where a point lies seen from an origin: (kilometres east, kilometres north)."""
    middle = math.radians((latitude + origin_latitude) / 2.0)
    east = wrap_longitude(longitude - origin_longitude) * math.cos(middle) * KM_PER_DEGREE
    north = (latitude - origin_latitude) * KM_PER_DEGREE
    return (east, north)


def origin_is_inside(corners):
    """Is the point (0, 0) inside the closed shape with these corners? Counts edge crossings."""
    inside = False
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1], strict=True):
        if (y1 > 0.0) != (y2 > 0.0):
            crossing_x = x1 + (0.0 - y1) * (x2 - x1) / (y2 - y1)
            if crossing_x > 0.0:
                inside = not inside
    return inside


def origin_to_segment(start, end):
    """Shortest distance from the point (0, 0) to the straight line piece from start to end."""
    (x1, y1), (x2, y2) = start, end
    dx, dy = x2 - x1, y2 - y1
    length_squared = dx * dx + dy * dy
    if length_squared == 0.0:
        return math.hypot(x1, y1)
    # How far along the piece the nearest point lies: 0 is the start, 1 is the end.
    along = max(0.0, min(1.0, -(x1 * dx + y1 * dy) / length_squared))
    return math.hypot(x1 + along * dx, y1 + along * dy)


def distance_to_outline_km(latitude, longitude, outline):
    """
    Distance in kilometres from a place to an outline given as (longitude, latitude) corners.
    0.0 when the place lies inside the outline.
    """
    corners = [to_local_km(lat, lon, latitude, longitude) for lon, lat in outline]
    if len(corners) >= 3 and origin_is_inside(corners):
        return 0.0
    pieces = zip(corners, corners[1:] + corners[:1], strict=True)
    return min(origin_to_segment(start, end) for start, end in pieces)
