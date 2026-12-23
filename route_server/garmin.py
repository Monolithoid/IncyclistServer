"""Copy the outdoor bike rides from Garmin's official Personal API into the store."""
import hashlib
import hmac
import logging
import os
import secrets
import time
import zipfile
from pathlib import Path

import fitdecode
from garmin_personal_api import GarminPersonalApiClient, HttpError, PersonalApiAuthenticator

from .fit import read_download
from .store import read_json, write_json

log = logging.getLogger(__name__)

RIDE_PREFIX = "garmin-a"
FULL_EVERY_S = 6 * 3600  # the whole history is listed this often, the newest page otherwise
PAUSE_S = 1.0  # between downloads, to stay far from Garmin's rate limit
PAGE_SIZE = 99
MAX_PAGES = 500
CYCLING_TYPE_ID = 2
MAX_FAILURES_IN_A_ROW = 3
NOT_OUTDOORS = {"indoor_cycling", "virtual_ride"}


def token_file(data_dir):
    return Path(data_dir) / "garmin" / "bearer.json"


def connect(data_dir, api_key):
    """Exchange the key for a short-lived token, reused until it is about to expire."""
    with PersonalApiAuthenticator(bearer_token_cache_file=token_file(data_dir)) as authenticator:
        token = authenticator.obtain_token(api_key)
    return GarminPersonalApiClient(token.access_token)


def is_outdoor_ride(activity):
    kind = activity.get("activityType") or {}
    key = kind.get("typeKey") or ""
    cycling = (kind.get("parentTypeId") == CYCLING_TYPE_ID
               or any(word in key for word in ("cycling", "biking", "bike")))
    return cycling and key not in NOT_OUTDOORS and activity.get("hasPolyline") is not False


def _activities(client, full):
    result = []
    for _ in range(MAX_PAGES):
        page = client.search_activities(start=len(result), limit=PAGE_SIZE)
        # anything unexpected must not be read as "every ride was deleted"
        if not isinstance(page, list):
            raise ValueError("unexpected activity list")
        result.extend(page)
        if not page or not full:
            return result
    raise ValueError("too many activity pages")


def _id_key(data_dir):
    path = data_dir / "id.key"
    if not path.is_file():
        data_dir.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(secrets.token_bytes(32))
    return path.read_bytes()


def public_id(store, garmin_id):
    """An opaque id: Garmin's own would lead back to the owner's profile."""
    digest = hmac.new(_id_key(store.data_dir), str(int(garmin_id)).encode(), hashlib.sha256)
    return RIDE_PREFIX + digest.hexdigest()[:16]


class Downloader:
    """Spaces out the downloads and lets a single broken item not block the others."""

    def __init__(self, pause):
        self.pause = pause
        self.failures = 0

    def __call__(self, download, *args):
        """Return the content, or None if this item cannot be downloaded for now."""
        self.pause(PAUSE_S)
        try:
            content = download(*args)
        except HttpError as error:
            if error.status_code != 404 and error.status_code < 500:
                raise  # refused: stop everything
            self.failures += 1
            if self.failures >= MAX_FAILURES_IN_A_ROW:
                raise
            return None
        self.failures = 0
        return content


def _save(store, route_id, title, content):
    try:
        store.save(route_id, title, read_download(content))
        return True
    except (ValueError, SyntaxError, zipfile.BadZipFile, fitdecode.FitError):
        return False  # no usable track in this file


def _remove_missing(store, present):
    """Delete only what two syncs in a row did not list: one odd answer erases nothing."""
    memory = store.data_dir / "missing.json"
    missing = {route["id"] for route in store.descriptions()
               if route["id"].startswith(RIDE_PREFIX) and not route.get("isDeleted")} - present
    for route_id in missing & set(read_json(memory, [])):
        store.delete(route_id)
    write_json(memory, sorted(missing))


def sync(client, store, pause=time.sleep, now=time.time):
    """Newest rides first. Only a listing of the whole history can tell what was removed."""
    full_file = store.data_dir / "last_full_sync.json"
    full = now() - read_json(full_file, 0) >= FULL_EVERY_S
    activities = _activities(client, full)
    download = Downloader(pause)
    trackless_file = store.data_dir / "trackless.json"
    trackless = set(read_json(trackless_file, []))
    present, added, skipped = set(), 0, 0
    for activity in filter(is_outdoor_ride, activities):
        route_id = public_id(store, activity["activityId"])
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
        content = download(client.download_activity, activity["activityId"])
        if content is None:
            skipped += 1
        elif _save(store, route_id, title, content):
            added += 1
        else:
            skipped += 1
            trackless.add(route_id)
            write_json(trackless_file, sorted(trackless))
    if full:
        _remove_missing(store, present)
        write_json(full_file, now())
    # counts only: names and positions stay out of the logs
    log.info("sync done: %d rides, %d new, %d skipped", len(present), added, skipped)
