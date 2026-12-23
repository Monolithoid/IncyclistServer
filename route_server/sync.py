"""When to synchronise. The API keeps serving what is on disk whatever happens here."""
import json
import logging
import time
from pathlib import Path

from .garmin import connect, has_token, sync

log = logging.getLogger(__name__)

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


def run_once(store, data_dir, hours, now=time.time, connect=connect, sync=sync):
    """Synchronise if it is time to."""
    state = read_state(data_dir)
    if not has_token(data_dir) or now() < state["next"]:
        return
    path = state_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    failures = state["failures"] + 1
    wait = min(hours * 3600 * 2 ** (failures - 1), MAX_WAIT_S)
    # written before trying: a crash in the middle counts as a failure
    path.write_text(json.dumps({"next": now() + wait, "failures": failures}), encoding="utf-8")
    try:
        sync(connect(data_dir), store)
    except Exception as error:  # 429, 403, expired token, network...
        status = getattr(getattr(error, "response", None), "status_code", None)
        log.warning("sync failed (%s, status %s), next try in %.0f h",
                    type(error).__name__, status, wait / 3600)
        return
    path.write_text(json.dumps({"next": now() + hours * 3600, "failures": 0}), encoding="utf-8")


def run_forever(store, data_dir, hours):
    if not has_token(data_dir):
        log.info("no Garmin token yet: run `python -m route_server.login`")
    while True:
        try:
            run_once(store, data_dir, hours)
        except Exception as error:  # e.g. disk full: keep the thread alive
            log.error("sync could not run (%s)", type(error).__name__)
        time.sleep(TICK_S)
