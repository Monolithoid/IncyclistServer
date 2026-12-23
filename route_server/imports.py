"""Routes dropped by hand, as GPX files, in the `import` folder of the data directory."""
import hashlib
import logging
import os

from .gpx import read_track
from .store import read_json, write_json

log = logging.getLogger(__name__)

PREFIX = "import-"
MAX_FILE_BYTES = 20 * 1024 * 1024


def import_folder(store):
    return store.data_dir / "import"


def import_gpx(store):
    """Mirror the folder: a new or changed file is saved, a removed one is deleted."""
    folder = import_folder(store)
    folder.mkdir(parents=True, exist_ok=True)
    memory = store.data_dir / "imported.json"
    seen, now_seen = read_json(memory, {}), {}
    present = set()
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != ".gpx" or not path.is_file():
            continue
        # a file name is not always valid UTF-8
        route_id = PREFIX + hashlib.sha256(os.fsencode(path.name)).hexdigest()[:16]
        present.add(route_id)  # kept as it was if the file is unreadable or half copied
        try:
            stat = path.stat()
            now_seen[route_id] = [stat.st_size, stat.st_mtime_ns]
            old = store.get(route_id)
            unchanged = seen.get(route_id) == now_seen[route_id] and not (old or {}).get("isDeleted")
            if unchanged or stat.st_size > MAX_FILE_BYTES:
                continue
            title = os.fsencode(path.stem).decode("utf-8", "replace")
            store.save(route_id, title, read_track(path.read_bytes()))
        except Exception:  # one bad file must not stop the others
            log.warning("an imported GPX file could not be read")
    if now_seen != seen:
        write_json(memory, now_seen)
    for route_id in store.ids():
        if route_id.startswith(PREFIX) and route_id not in present:
            store.delete(route_id)
