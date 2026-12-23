"""When to synchronise. The API keeps serving what is on disk whatever happens here."""
import hashlib
import json
import logging
import time
from pathlib import Path

from .garmin import connect, sync, token_file
from .imports import import_gpx

log = logging.getLogger(__name__)

MIN_MINUTES = 5.0
MAX_WAIT_S = 24 * 3600
TICK_S = 60


def state_file(data_dir):
    # on disk, so that restarting the container does not hit Garmin again
    return Path(data_dir) / "sync_state.json"


def read_state(data_dir):
    try:
        return json.loads(state_file(data_dir).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {"next": 0, "failures": 0}


def run_once(store, data_dir, api_key, minutes, now=time.time, connect=connect, sync=sync):
    """Synchronise if it is time to."""
    if not api_key:
        return
    state = read_state(data_dir)
    fingerprint = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    if state.get("key") != fingerprint:  # a new key is tried right away
        state = {"next": 0, "failures": 0}
    if now() < state["next"]:
        return
    path = state_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    def remember(wait, failures):
        path.write_text(json.dumps({"next": now() + wait, "failures": failures,
                                    "key": fingerprint}), encoding="utf-8")

    failures = state["failures"] + 1
    wait = min(minutes * 60 * 2 ** (failures - 1), MAX_WAIT_S)
    remember(wait, failures)  # before trying: a crash in the middle counts as a failure
    try:
        sync(connect(data_dir, api_key), store)
    except Exception as error:  # 401, 429, network...
        status = getattr(error, "status_code", None)
        if status == 401:
            token_file(data_dir).unlink(missing_ok=True)
        hint = ": check GARMIN_API_KEY, it may have expired" if status == 401 else ""
        # never the message: it can quote the response
        log.warning("sync failed (%s, status %s)%s, next try in %.0f min",
                    type(error).__name__, status, hint, wait / 60)
        return
    remember(minutes * 60, 0)


def run_forever(store, data_dir, api_key, minutes):
    if not api_key:
        log.info("no GARMIN_API_KEY: nothing to synchronise")
    while True:
        try:
            import_gpx(store)
        except Exception as error:
            log.error("import could not run (%s)", type(error).__name__)
        try:
            run_once(store, data_dir, api_key, minutes)
        except Exception as error:  # e.g. disk full: keep the thread alive
            log.error("sync could not run (%s)", type(error).__name__)
        time.sleep(TICK_S)
