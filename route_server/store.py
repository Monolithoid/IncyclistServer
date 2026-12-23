"""Routes on disk: per route, the detail Incyclist asks for and a small summary for the list."""
import json
import os
import re
import tempfile
from pathlib import Path

from .geo import ascent_m, build_points

ROUTE_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


SUMMARY_KEYS = ("id", "title", "distance", "elevation", "version", "isDeleted")


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def read_json(path, default):
    content = _read(path)
    return default if content is None else content


def write_json(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False,
                                     encoding="utf-8", suffix=".tmp") as tmp:
        json.dump(content, tmp, allow_nan=False)
    os.replace(tmp.name, path)  # a reader never sees half a file


class Store:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.directory = Path(data_dir) / "routes"
        self.index = Path(data_dir) / "index"

    def get(self, route_id):
        if not ROUTE_ID.fullmatch(route_id):
            return None
        return _read(self.directory / f"{route_id}.json")

    def ids(self):
        return sorted(path.stem for path in self.directory.glob("*.json"))

    def _write(self, route):
        if not ROUTE_ID.fullmatch(route["id"]):
            raise ValueError("invalid route id")
        write_json(self.directory / f"{route['id']}.json", route)
        self._summarise(route)

    def _summarise(self, route):
        summary = {key: route[key] for key in SUMMARY_KEYS if key in route}
        summary["points"] = {"id": route["id"]}  # tells Incyclist there is a GPS track
        write_json(self.index / f"{route['id']}.json", summary)
        return summary

    def save(self, route_id, title, track):
        """Create or update a route; the version only grows when the content changes."""
        points = build_points(track)
        if len(points) < 2:
            raise ValueError("a route needs at least two points")
        route = {"id": route_id, "title": title, "distance": points[-1]["routeDistance"],
                 "elevation": ascent_m(points), "points": points}
        old = self.get(route_id)
        if old and not old.get("isDeleted") \
                and all(old.get(key) == value for key, value in route.items()):
            return old
        route["version"] = old["version"] + 1 if old else 1
        self._write(route)
        return route

    def rename(self, route_id, title):
        old = self.get(route_id)
        if old and not old.get("isDeleted") and old["title"] != title:
            self._write({**old, "title": title, "version": old["version"] + 1})

    def delete(self, route_id):
        """Erase the track and its name, but keep a marker so that Incyclist learns the route is gone."""
        old = self.get(route_id)
        if old and not old.get("isDeleted"):
            self._write({"id": route_id, "title": "Deleted route", "distance": 0,
                         "elevation": 0, "isDeleted": True, "version": old["version"] + 1})

    def descriptions(self):
        result = []
        for route_id in self.ids():
            summary = _read(self.index / f"{route_id}.json")
            if summary is None:  # stored before there was an index
                summary = self._summarise(self.get(route_id))
            result.append(summary)
        return result
