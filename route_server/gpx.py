"""Read the track of a GPX file."""
from xml.etree import ElementTree


def _name(element):
    return element.tag.rsplit("}", 1)[-1]


def read_track(content):
    """Return (lat, lng, elevation or None) for every track or route point."""
    track = []
    for element in ElementTree.fromstring(content).iter():
        if _name(element) not in ("trkpt", "rtept"):
            continue
        elevation = next((child.text for child in element if _name(child) == "ele"), None)
        track.append((float(element.get("lat")), float(element.get("lon")),
                      float(elevation) if elevation else None))
    return track
