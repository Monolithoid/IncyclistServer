"""Routes on disk: one JSON file per route, holding the detail Incyclist asks for."""
import json
import os
import re
import tempfile
from pathlib import Path

from .geo import ascent_m, build_points

ROUTE_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


class Store:
    def __init__(self, data_dir):
        self.directory = Path(data_dir) / "routes"

    def _path(self, route_id):
        if not ROUTE_ID.fullmatch(route_id):
            return None
        return self.directory / f"{route_id}.json"

    def get(self, route_id):
        path = self._path(route_id)
        if path is None:
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def _write(self, route):
        path = self._path(route["id"])
        if path is None:
            raise ValueError("invalid route id")
        self.directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=self.directory, delete=False,
                                         encoding="utf-8", suffix=".tmp") as tmp:
            json.dump(route, tmp)
        os.replace(tmp.name, path)  # a reader never sees half a file

    def save(self, route_id, title, track):
        """Create or update a route; the version only grows when the content changes."""
        points = build_points(track)
        if len(points) < 2:
            raise ValueError("a route needs at least two points")
        route = {"id": route_id, "title": title, "distance": points[-1]["routeDistance"],
                 "elevation": ascent_m(points), "points": points}
        old = self.get(route_id)
        if old and all(old.get(key) == value for key, value in route.items()) \
                and not old.get("isDeleted"):
            return old
        route["version"] = old["version"] + 1 if old else 1
        self._write(route)
        return route

    def delete(self, route_id):
        """Keep a marker, so that Incyclist learns the route is gone."""
        old = self.get(route_id)
        if old and not old.get("isDeleted"):
            self._write({**old, "isDeleted": True, "version": old["version"] + 1})

    def descriptions(self):
        result = []
        for path in sorted(self.directory.glob("*.json")):
            route = self.get(path.stem)
            if route is None:
                continue
            description = {key: route[key] for key in
                           ("id", "title", "distance", "elevation", "version")}
            description["points"] = {"id": route["id"]}  # tells Incyclist there is a GPS track
            if route.get("isDeleted"):
                description["isDeleted"] = True
            result.append(description)
        return result
