"""Read the track of a GPX file."""
from math import isfinite
from xml.etree import ElementTree


def _name(element):
    return element.tag.rsplit("}", 1)[-1]


def read_track(content):
    """Return (lat, lng, elevation or None) for every track or route point."""
    track = []
    for element in ElementTree.fromstring(content).iter():
        if _name(element) not in ("trkpt", "rtept"):
            continue
        lat, lng = float(element.get("lat")), float(element.get("lon"))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):  # also rejects NaN
            continue
        text = next((child.text for child in element if _name(child) == "ele"), None)
        elevation = float(text) if text else None
        if elevation is not None and not isfinite(elevation):
            elevation = None
        track.append((lat, lng, elevation))
    return track
