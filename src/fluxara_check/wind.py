"""
The wind at a site when a satellite passed, from ERA5.

ERA5 is ECMWF's reanalysis of the weather, hour by hour on a 0.25 degree grid, served by the
Copernicus Climate Data Store (CDS) of the Copernicus Climate Change Service (Hersbach et al.
2020, doi:10.1002/qj.3803; dataset doi:10.24381/cds.adbb2d47). For the last few months it
serves ERA5T, an early release that the final ERA5 replaces about two to three months later.
Each value keeps the version it came from (expver: 0001 final, 0005 ERA5T).

The wind at the site is the 10 m wind of the four grid points around it, weighted by distance
in latitude and longitude, and between the two hours around the pass, weighted by time (D-067).
The east and north parts of the wind are blended, then turned into a speed and the direction
it comes from. Below 2 m/s the wind is marked too calm for a rate (D-068).

A wind is an observation of the weather model. It says nothing about who or what made a patch.
"""
import math
import pathlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy

DATASET = "reanalysis-era5-single-levels"
CDS_URL = "https://cds.climate.copernicus.eu/api"
VARIABLES = ["10m_u_component_of_wind", "10m_v_component_of_wind", "surface_pressure"]
BOX_DEG = 0.5
CALM_MS = 2.0
VERSIONS = {"0001": "ERA5", "0005": "ERA5T"}
ERA5_DOI = "doi:10.24381/cds.adbb2d47"
ERA5_PAPER = "Hersbach et al. 2020, doi:10.1002/qj.3803"
COMPASS = [
    "north", "north-northeast", "northeast", "east-northeast",
    "east", "east-southeast", "southeast", "south-southeast",
    "south", "south-southwest", "southwest", "west-southwest",
    "west", "west-northwest", "northwest", "north-northwest",
]


class WindError(ValueError):
    """No wind can be given for a pass. The message says why, in plain words."""


@dataclass(frozen=True)
class Wind:
    """The 10 m wind at a site at one moment, and where it came from."""

    u: float
    v: float
    surface_pressure_pa: float
    hours: tuple
    versions: tuple
    points: tuple

    @property
    def speed(self):
        return math.hypot(self.u, self.v)

    @property
    def from_deg(self):
        """The direction the wind comes from, in degrees clockwise from north."""
        return math.degrees(math.atan2(-self.u, -self.v)) % 360

    @property
    def calm(self):
        return self.speed < CALM_MS

    @property
    def version(self):
        names = sorted({VERSIONS.get(code, f"ERA5 expver {code}") for code in self.versions})
        return " and ".join(names)


def compass(degrees):
    """The direction in words, one of 16 points: 340 degrees is north-northwest."""
    return COMPASS[int((degrees % 360) / 22.5 + 0.5) % 16]


def hours_around(moment):
    """The two whole hours around a moment, in UTC. A moment on the hour gives that hour twice."""
    moment = moment.astimezone(UTC)
    before = moment.replace(minute=0, second=0, microsecond=0)
    after = before if moment == before else before + timedelta(hours=1)
    return before, after


def requests_for(latitude, longitude, moment):
    """
    The CDS requests for the hours around a pass, one for each calendar day they fall on,
    for a box of BOX_DEG degrees each way around the site. Returns a list of (day, request).
    """
    by_day = {}
    for hour in hours_around(moment):
        by_day.setdefault(hour.date(), set()).add(hour.strftime("%H:00"))
    area = [
        round(latitude + BOX_DEG, 2), round(longitude - BOX_DEG, 2),
        round(latitude - BOX_DEG, 2), round(longitude + BOX_DEG, 2),
    ]
    found = []
    for day, hours in sorted(by_day.items()):
        found.append((day, {
            "product_type": ["reanalysis"],
            "variable": list(VARIABLES),
            "year": [f"{day:%Y}"],
            "month": [f"{day:%m}"],
            "day": [f"{day:%d}"],
            "time": sorted(hours),
            "data_format": "netcdf",
            "download_format": "unarchived",
            "area": area,
        }))
    return found


def text_of(value):
    if isinstance(value, bytes):
        return value.decode("ascii", "replace").strip()
    return str(value).strip()


def read_era5(path):
    """
    One ERA5 file from the CDS, as numpy arrays: times (UTC), latitudes, longitudes, u10, v10
    and sp by time, latitude and longitude, and the version (expver) of each time.
    """
    import netCDF4

    with netCDF4.Dataset(path) as data:
        names = set(data.variables)
        missing = {"valid_time", "latitude", "longitude", "u10", "v10", "sp"} - names
        if missing:
            raise WindError(f"the ERA5 file {pathlib.Path(path).name} lacks {', '.join(sorted(missing))}")
        times = data.variables["valid_time"]
        if getattr(times, "units", "") not in ("seconds since 1970-01-01",):
            raise WindError(f"the ERA5 file gives its times in {getattr(times, 'units', 'no units')}, not seconds since 1970")
        moments = [datetime.fromtimestamp(int(second), UTC) for second in numpy.asarray(times[:])]
        fields = {name: numpy.ma.filled(numpy.ma.asarray(data.variables[name][:], dtype=float), numpy.nan) for name in ("u10", "v10", "sp")}
        if "expver" in names:
            versions = [text_of(code) for code in numpy.atleast_1d(data.variables["expver"][:])]
        else:
            versions = ["unknown"] * len(moments)
        return {
            "times": moments,
            "latitudes": numpy.asarray(data.variables["latitude"][:], dtype=float),
            "longitudes": numpy.asarray(data.variables["longitude"][:], dtype=float),
            "versions": versions,
            **fields,
        }


def join(parts):
    """Several ERA5 files of the same box as one, by time. Repeated hours are kept once."""
    if not parts:
        raise WindError("no ERA5 file was read")
    first = parts[0]
    for part in parts[1:]:
        if not (numpy.array_equal(part["latitudes"], first["latitudes"]) and numpy.array_equal(part["longitudes"], first["longitudes"])):
            raise WindError("the ERA5 files do not cover the same grid")
    chosen = {}
    for number, part in enumerate(parts):
        for index, moment in enumerate(part["times"]):
            chosen.setdefault(moment, (number, index))
    order = sorted(chosen)
    joined = {"times": order, "latitudes": first["latitudes"], "longitudes": first["longitudes"]}
    joined["versions"] = [parts[chosen[moment][0]]["versions"][chosen[moment][1]] for moment in order]
    for name in ("u10", "v10", "sp"):
        joined[name] = numpy.stack([parts[chosen[moment][0]][name][chosen[moment][1]] for moment in order])
    return joined


def bracket(values, wanted, what):
    """The two neighbouring grid indexes around a value and the weight of the second one."""
    order = numpy.argsort(values)
    ordered = values[order]
    if not ordered[0] <= wanted <= ordered[-1] or len(ordered) < 2:
        raise WindError(f"the site's {what} {wanted} is outside the ERA5 grid of the file")
    high = int(numpy.searchsorted(ordered, wanted, side="right"))
    high = min(max(high, 1), len(ordered) - 1)
    low = high - 1
    weight = (wanted - ordered[low]) / (ordered[high] - ordered[low])
    return int(order[low]), int(order[high]), float(weight)


def wind_at(fields, latitude, longitude, moment):
    """
    The 10 m wind at a site at a moment: the four grid points around the site weighted by
    distance in latitude and longitude, then the two hours around the moment weighted by time.
    """
    moment = moment.astimezone(UTC)
    times = fields["times"]
    before, after = hours_around(moment)
    if before not in times or after not in times:
        raise WindError(f"the ERA5 files hold no wind for {before:%Y-%m-%d %H:%M} and {after:%H:%M} UTC")
    i0, i1, wy = bracket(fields["latitudes"], latitude, "latitude")
    j0, j1, wx = bracket(fields["longitudes"], longitude, "longitude")
    corners = ((i0, j0, (1 - wy) * (1 - wx)), (i0, j1, (1 - wy) * wx), (i1, j0, wy * (1 - wx)), (i1, j1, wy * wx))
    span = (after - before).total_seconds()
    wt = 0.0 if span == 0 else (moment - before).total_seconds() / span
    values = {}
    for name in ("u10", "v10", "sp"):
        at = []
        for hour in (before, after):
            grid = fields[name][times.index(hour)]
            at.append(sum(weight * grid[i, j] for i, j, weight in corners))
        values[name] = (1 - wt) * at[0] + wt * at[1]
        if not math.isfinite(values[name]):
            raise WindError(f"the ERA5 file has no value of {name} at a grid point around the site")
    points = tuple(
        (float(fields["latitudes"][i]), float(fields["longitudes"][j]), round(float(weight), 4)) for i, j, weight in corners
    )
    hours = tuple(sorted({before, after}))
    versions = tuple(fields["versions"][times.index(hour)] for hour in hours)
    return Wind(
        u=float(values["u10"]), v=float(values["v10"]), surface_pressure_pa=float(values["sp"]),
        hours=hours, versions=versions, points=points,
    )


def cds_client(key):
    """The CDS client of ECMWF's cdsapi package, with the key from .env. The key is never printed."""
    import cdsapi

    return cdsapi.Client(url=CDS_URL, key=key, quiet=True)


def fetch_era5(client, latitude, longitude, moment, folder, say=None):
    """
    Download the ERA5 files for a pass into folder and read them. Returns the joined fields
    and, for each file, its name, request and the time it was asked for. say, if given, is
    told before each request and after each file, as a new request can wait hours (D-077).
    """
    say = say or (lambda text: None)
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for day, request in requests_for(latitude, longitude, moment):
        target = folder / f"era5_{day:%Y%m%d}_{'_'.join(hour[:2] for hour in request['time'])}.nc"
        asked = datetime.now(UTC)
        say(
            f"    asking the Climate Data Store for {day:%Y-%m-%d} {' and '.join(request['time'])} UTC at"
            f" {asked:%H:%M} UTC; a new request can wait in its queue for hours"
        )
        client.retrieve(DATASET, request, str(target))
        if not target.is_file():
            raise WindError("the CDS answered but no file was saved")
        waited = (datetime.now(UTC) - asked).total_seconds()
        say(f"    got {target.name}, {target.stat().st_size} bytes, after {waited:.0f} s")
        files.append({"file": target, "request": request, "asked_at": asked.isoformat(timespec="seconds")})
    return join([read_era5(item["file"]) for item in files]), files


def wind_text(wind):
    """The line under a dark patch about the wind at the pass."""
    text = (
        f"  * Wind at the pass, 10 m above the ground: about {wind['speed_ms']:.1f} m/s from the"
        f" {compass(wind['from_deg'])} ({wind['source']}, the weather model of ECMWF, not measured at the site)."
    )
    if wind["calm"]:
        text += f" Below {CALM_MS:g} m/s the wind is too calm and too uncertain to work out a rate."
    return text
