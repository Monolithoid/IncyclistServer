"""A made-up loop, to try the server without any real data."""
from math import cos, pi, radians, sin

DEMO_ID = "demo-loop"
CENTRE = (45.0, 6.0)
RADIUS_M = 800
STEPS = 200


def demo_track():
    for i in range(STEPS + 1):
        angle = 2 * pi * i / STEPS
        lat = CENTRE[0] + RADIUS_M * sin(angle) / 111_320
        lng = CENTRE[1] + RADIUS_M * cos(angle) / (111_320 * cos(radians(CENTRE[0])))
        yield round(lat, 6), round(lng, 6), round(500 + 30 * sin(angle), 1)


def apply_demo(store, enabled):
    if enabled:
        store.save(DEMO_ID, "Demo loop (made up)", demo_track())
    else:
        store.delete(DEMO_ID)
