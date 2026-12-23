"""Copy the favourite outdoor bike rides from Garmin's official Personal API into the store."""
import hashlib
import hmac
import logging
import os
import secrets
import time
from pathlib import Path

from garmin_personal_api import (
    GarminPersonalApiClient,
    GarminPersonalApiError,
    HttpError,
    PersonalApiAuthenticator,
)

from .fit import read_download
from .store import read_json, write_json

log = logging.getLogger(__name__)

RIDE_PREFIX = "garmin-a"
PAUSE_S = 1.0  # between downloads, to stay far from Garmin's rate limit
PAGE_SIZE = 99
MAX_PAGES = 100
CYCLING_TYPE_ID = 2
MAX_FAILURES_IN_A_ROW = 3
RETRY_S = 24 * 3600  # before asking again for a file that was missing or broken
FEW_REMOVALS = 3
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


def is_favorite(activity):
    # everything served is public: publish only on an explicit yes
    return activity.get("favorite", activity.get("isFavorite")) is True


def _favorites(client):
    result = []
    for _ in range(MAX_PAGES):
        # the library's search_activities() has no favourite filter
        page = client.get("/activitylist-service/activities/search/activities",
                          params={"start": len(result), "limit": PAGE_SIZE, "favorite": 1})
        # anything unexpected must not be read as "every ride was removed"
        if not isinstance(page, list):
            raise ValueError("unexpected activity list")
        if not page:
            flags = (a.get("favorite", a.get("isFavorite")) for a in result)
            if result and not any(isinstance(flag, bool) for flag in flags):
                raise ValueError("the activity list does not say what is a favourite")
            return result
        result.extend(page)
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

    @property
    def gave_up(self):
        return self.failures >= MAX_FAILURES_IN_A_ROW

    def __call__(self, download, *args):
        """Return the content, or None if this item cannot be downloaded for now."""
        self.pause(PAUSE_S)
        try:
            content = download(*args)
        except HttpError as error:
            if error.status_code == 404:  # about this item only
                return None
            if error.status_code < 500:
                raise  # refused: stop everything
            self.failures += 1
            return None
        except GarminPersonalApiError:  # e.g. an empty file
            return None
        self.failures = 0
        return content


def _save(store, route_id, title, content, now):
    """Return None once saved, else when to try this file again (0: never)."""
    try:
        track = read_download(content)
        if len(track) < 2:
            # a sound file without GPS stays so; no file at all may be a passing problem
            return 0
        store.save(route_id, title, track)
    except OSError:
        raise  # our disk, not the file
    except Exception:  # zip, FIT and XML readers fail in many ways
        return now + RETRY_S
    return None


def _remove_missing(store, present, now):
    """Erase what is no longer listed, but only once a later sync confirms it.

    When most rides vanish at once, a problem at Garmin is likelier than a decision:
    wait a day before believing it.
    """
    memory = store.data_dir / "missing.json"
    since = read_json(memory, {})
    live = {route["id"] for route in store.descriptions()
            if route["id"].startswith(RIDE_PREFIX) and not route.get("isDeleted")}
    missing = live - present
    delay = RETRY_S if len(missing) > max(FEW_REMOVALS, len(live) / 2) else 0
    for route_id in missing & set(since):
        if now - since[route_id] >= delay:
            store.delete(route_id)
    write_json(memory, {route_id: since.get(route_id, now) for route_id in missing})


def sync(client, store, pause=time.sleep, now=time.time):
    activities = _favorites(client)
    download = Downloader(pause)
    unusable_file = store.data_dir / "unusable.json"
    unusable = read_json(unusable_file, {})  # route id -> when to try again, 0: never
    present, added, skipped = set(), 0, 0
    for activity in filter(is_outdoor_ride, filter(is_favorite, activities)):
        route_id = public_id(store, activity["activityId"])
        present.add(route_id)
        day = (activity.get("startTimeLocal") or "")[:10]
        title = f"{activity.get('activityName') or 'Ride'} ({day})"
        old = store.get(route_id)
        if old and not old.get("isDeleted"):  # a recorded track does not change
            store.rename(route_id, title)
            continue
        retry = unusable.get(route_id)
        if download.gave_up or (retry is not None and (retry == 0 or now() < retry)):
            skipped += 1
            continue
        content = download(client.download_activity, activity["activityId"])
        retry = now() + RETRY_S if content is None else _save(store, route_id, title, content, now())
        if retry is None:
            added += 1
            unusable.pop(route_id, None)
        else:
            skipped += 1
            unusable[route_id] = retry
        write_json(unusable_file, unusable)
    _remove_missing(store, present, now())
    # counts only: names and positions stay out of the logs
    log.info("sync done: %d rides, %d new, %d skipped", len(present), added, skipped)
    if download.gave_up:
        raise RuntimeError("downloads keep failing")  # back off
