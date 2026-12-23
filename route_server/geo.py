"""Turn raw track points into the point format Incyclist reads."""
from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_M = 6_371_000
MIN_STEP_M = 5.0  # closer points are GPS noise, make slopes explode and bloat long rides


def distance_m(a, b):
    lat1, lng1, lat2, lng2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(sqrt(h))


def build_points(track):
    """track: iterable of (lat, lng, elevation in metres or None)."""
    points = []
    total = 0.0
    previous = None
    elevation = 0.0
    for lat, lng, ele in track:
        step = distance_m(previous, (lat, lng)) if previous else 0.0
        if previous and step < MIN_STEP_M:
            continue
        if ele is None:
            ele = elevation
        elevation = ele
        previous = (lat, lng)
        total += step
        points.append({"lat": lat, "lng": lng, "elevation": ele,
                       "distance": step, "routeDistance": total, "slope": 0.0,
                       "cnt": len(points)})

    # the slope of a point is the one of the stretch that starts there
    for point, following in zip(points, points[1:]):
        point["slope"] = (following["elevation"] - point["elevation"]) / following["distance"] * 100
    if len(points) > 1:
        points[-1]["slope"] = points[-2]["slope"]
    return points


def ascent_m(points):
    return sum(max(0.0, b["elevation"] - a["elevation"]) for a, b in zip(points, points[1:]))
