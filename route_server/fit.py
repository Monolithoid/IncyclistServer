"""Read the GPS track of an activity downloaded from Garmin (a zipped original file)."""
import io
import zipfile

import fitdecode

from .gpx import read_track

MAX_FILE_BYTES = 50 * 1024 * 1024
SEMICIRCLE_DEGREES = 180 / 2 ** 31


def _value(frame, *names):
    for name in names:
        value = frame.get_value(name, fallback=None)
        if value is not None:
            return value
    return None


def read_fit(content):
    """Return (lat, lng, elevation or None) for every record that has a position."""
    track = []
    with fitdecode.FitReader(io.BytesIO(content)) as reader:
        for frame in reader:
            if frame.frame_type != fitdecode.FIT_FRAME_DATA or frame.name != "record":
                continue
            lat = _value(frame, "position_lat")
            lng = _value(frame, "position_long")
            if lat is not None and lng is not None:
                track.append((lat * SEMICIRCLE_DEGREES, lng * SEMICIRCLE_DEGREES,
                              _value(frame, "enhanced_altitude", "altitude")))
    return track


def read_download(content):
    """The original file is a FIT from a watch, or a GPX imported by hand."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        for info in archive.infolist():
            reader = {"fit": read_fit, "gpx": read_track}.get(info.filename.rsplit(".", 1)[-1].lower())
            if reader and info.file_size <= MAX_FILE_BYTES:
                return reader(archive.read(info))
    return []
