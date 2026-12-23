"""Routes dropped by hand, as GPX files, in the `import` folder of the data directory."""
import hashlib
import logging

from .gpx import read_track

log = logging.getLogger(__name__)

PREFIX = "import-"
MAX_FILE_BYTES = 20 * 1024 * 1024


def import_folder(store):
    return store.data_dir / "import"


def import_gpx(store):
    """Mirror the folder: a new or changed file is saved, a removed one is deleted."""
    folder = import_folder(store)
    folder.mkdir(parents=True, exist_ok=True)
    present = set()
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != ".gpx" or not path.is_file():
            continue
        route_id = PREFIX + hashlib.sha256(path.name.encode()).hexdigest()[:16]
        present.add(route_id)  # kept as it was if the file is unreadable or half copied
        try:
            if path.stat().st_size <= MAX_FILE_BYTES:
                store.save(route_id, path.stem, read_track(path.read_bytes()))
        except (OSError, ValueError, SyntaxError, TypeError):
            log.warning("an imported GPX file could not be read")
    for route_id in store.ids():
        if route_id.startswith(PREFIX) and route_id not in present:
            store.delete(route_id)
