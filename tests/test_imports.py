"""Every track here is made up."""
from route_server.imports import import_folder, import_gpx
from route_server.store import Store

from test_garmin import GPX


def test_folder_is_mirrored(tmp_path):
    store = Store(tmp_path)
    import_gpx(store)
    path = import_folder(store) / "Tour.gpx"
    path.write_bytes(GPX)
    import_gpx(store)
    import_gpx(store)
    [route] = store.descriptions()
    assert (route["title"], route["version"]) == ("Tour", 1)

    path.write_bytes(GPX[:40])  # half copied: what was there stays
    import_gpx(store)
    assert not store.descriptions()[0].get("isDeleted")

    path.unlink()
    import_gpx(store)
    assert store.descriptions()[0]["isDeleted"]
