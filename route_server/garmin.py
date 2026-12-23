"""Copy courses and outdoor bike rides from Garmin Connect into the store."""
import hashlib
import hmac
import logging
import os
import secrets
import time
from datetime import date, timedelta
from pathlib import Path

from garminconnect import Garmin, GarminConnectConnectionError, GarminConnectNotFoundError

from .gpx import read_track
from .store import read_json, write_json

log = logging.getLogger(__name__)

COURSE_PREFIX = "garmin-c"
RIDE_PREFIX = "garmin-a"
HISTORY_DAYS = 365
PAUSE_S = 1.0  # between downloads, to stay far from Garmin's rate limit
CYCLING_TYPE_ID = 2
MAX_FAILURES_IN_A_ROW = 3
NOT_OUTDOORS = {"indoor_cycling", "virtual_ride"}


def token_dir(data_dir):
    return Path(data_dir) / "garmin"


def has_token(data_dir):
    return (token_dir(data_dir) / "garmin_tokens.json").is_file()


def connect(data_dir):
    """Reuse the saved token: never a password login here."""
    client = Garmin()
    client.login(str(token_dir(data_dir)))
    return client


def is_outdoor_ride(activity):
    kind = activity.get("activityType") or {}
    key = kind.get("typeKey") or ""
    cycling = (kind.get("parentTypeId") == CYCLING_TYPE_ID
               or any(word in key for word in ("cycling", "biking", "bike")))
    return cycling and key not in NOT_OUTDOORS and activity.get("hasPolyline") is not False


def _courses(client):
    answer = client.get_courses()
    if isinstance(answer, dict):
        answer = answer.get("coursesForUser")
    # anything unexpected must not be read as "every course was deleted"
    if not isinstance(answer, list):
        raise ValueError("unexpected course list")
    return answer


def _id_key(data_dir):
    path = data_dir / "id.key"
    if not path.is_file():
        data_dir.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(secrets.token_bytes(32))
    return path.read_bytes()


def public_id(store, prefix, garmin_id):
    """An opaque id: Garmin's own would lead back to the owner's profile."""
    digest = hmac.new(_id_key(store.data_dir), str(int(garmin_id)).encode(), hashlib.sha256)
    return prefix + digest.hexdigest()[:16]


class Downloader:
    """Spaces out the downloads and lets a single broken item not block the others."""

    def __init__(self, pause):
        self.pause = pause
        self.failures = 0

    def __call__(self, download, *args, **kwargs):
        """Return the content, or None if this item cannot be downloaded for now."""
        self.pause(PAUSE_S)
        try:
            content = download(*args, **kwargs)
        except GarminConnectConnectionError as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            missing = isinstance(error, GarminConnectNotFoundError)
            if not missing and not (status and status >= 500):
                raise  # refused or unreachable: stop everything
            self.failures += 1
            if self.failures >= MAX_FAILURES_IN_A_ROW:
                raise
            return None
        self.failures = 0
        return content


def _save(store, route_id, title, content):
    try:
        store.save(route_id, title, read_track(content))
        return True
    except (ValueError, SyntaxError):  # no usable track in this file
        return False


def _remove_missing(store, prefix, present):
    """Delete only what two syncs in a row did not list: one odd answer erases nothing."""
    memory = store.data_dir / f"missing-{prefix}.json"
    missing = {route["id"] for route in store.descriptions()
               if route["id"].startswith(prefix) and not route.get("isDeleted")} - present
    for route_id in missing & set(read_json(memory, [])):
        store.delete(route_id)
    write_json(memory, sorted(missing))


def sync_courses(client, store, download):
    present, skipped = set(), 0
    for course in _courses(client):
        route_id = public_id(store, COURSE_PREFIX, course["courseId"])
        present.add(route_id)
        content = download(client.download_course, course["courseId"], fmt="gpx")
        title = course.get("courseName") or "Course"
        skipped += content is None or not _save(store, route_id, title, content)
    _remove_missing(store, COURSE_PREFIX, present)
    return len(present), skipped


def sync_rides(client, store, download, today):
    start = today - timedelta(days=HISTORY_DAYS)
    activities = client.get_activities_by_date(start.isoformat(), today.isoformat())
    trackless_file = store.data_dir / "trackless.json"
    trackless = set(read_json(trackless_file, []))
    present, skipped = set(), 0
    for activity in filter(is_outdoor_ride, activities):
        route_id = public_id(store, RIDE_PREFIX, activity["activityId"])
        present.add(route_id)
        day = (activity.get("startTimeLocal") or "")[:10]
        title = f"{activity.get('activityName') or 'Ride'} ({day})"
        old = store.get(route_id)
        if old and not old.get("isDeleted"):  # a recorded track does not change
            store.rename(route_id, title)
            continue
        if route_id in trackless:
            skipped += 1
            continue
        content = download(client.download_activity, activity["activityId"],
                           dl_fmt=Garmin.ActivityDownloadFormat.GPX)
        if content is None:
            skipped += 1
        elif not _save(store, route_id, title, content):
            skipped += 1
            trackless.add(route_id)
            write_json(trackless_file, sorted(trackless))
    _remove_missing(store, RIDE_PREFIX, present)
    return len(present), skipped


def sync(client, store, pause=time.sleep, today=None):
    download = Downloader(pause)
    courses, bad_courses = sync_courses(client, store, download)
    rides, bad_rides = sync_rides(client, store, download, today or date.today())
    # counts only: names and positions stay out of the logs
    log.info("sync done: %d courses, %d rides, %d skipped",
             courses, rides, bad_courses + bad_rides)
