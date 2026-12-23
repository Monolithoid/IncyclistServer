import json

import pytest

from route_server.app import create_app
from route_server.demo import DEMO_ID, apply_demo
from route_server.geo import build_points
from route_server.store import Store

TRACK = [(45.0, 6.0, 500.0), (45.001, 6.0, 505.0), (45.002, 6.0, 503.0)]


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def call(store, path, query="", method="GET"):
    answer = {}

    def start_response(status, headers):
        answer["status"] = int(status.split()[0])
        answer["headers"] = dict(headers)

    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query}
    body = b"".join(create_app(store)(environ, start_response))
    return answer["status"], json.loads(body) if body else None, answer["headers"]


def test_points_have_distances_and_slopes():
    points = build_points(TRACK)
    assert [p["cnt"] for p in points] == [0, 1, 2]
    assert points[1]["distance"] == pytest.approx(111.2, abs=0.5)
    assert points[2]["routeDistance"] == pytest.approx(222.4, abs=1)
    assert points[0]["slope"] == pytest.approx(4.5, abs=0.1)
    assert points[2]["slope"] == points[1]["slope"] < 0


def test_points_skip_duplicates_and_fill_missing_elevation():
    points = build_points([(45.0, 6.0, 500.0), (45.0, 6.0, 900.0), (45.001, 6.0, None)])
    assert [p["elevation"] for p in points] == [500.0, 500.0]


def test_version_grows_only_when_content_changes(store):
    assert store.save("garmin-c1", "A", TRACK)["version"] == 1
    assert store.save("garmin-c1", "A", TRACK)["version"] == 1
    assert store.save("garmin-c1", "B", TRACK)["version"] == 2
    store.delete("garmin-c1")
    assert store.descriptions()[0]["isDeleted"] is True
    assert store.descriptions()[0]["version"] == 3
    assert "isDeleted" not in store.save("garmin-c1", "B", TRACK)


def test_listing_and_detail(store):
    assert call(store, "/", "type=route")[1] == []
    store.save("garmin-c1", "A", TRACK)
    status, routes, headers = call(store, "/", "type=route")
    assert status == 200
    assert routes[0]["points"] == {"id": "garmin-c1"}
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert len(call(store, "/garmin-c1")[1]["points"]) == 3
    assert call(store, "/", "type=video")[1] == []


@pytest.mark.parametrize("path,query,method", [
    ("/", "", "GET"),
    ("/unknown", "", "GET"),
    ("/../secret", "", "GET"),
    ("/garmin-c1/preview", "", "GET"),
    ("/garmin-c1", "", "POST"),
    ("/", "type=route", "DELETE"),
])
def test_everything_else_is_404(store, path, query, method):
    store.save("garmin-c1", "A", TRACK)
    assert call(store, path, query, method)[0] == 404


def test_demo_route_can_be_enabled_then_removed(store):
    apply_demo(store, True)
    assert store.get(DEMO_ID)["distance"] == pytest.approx(5026, abs=20)
    apply_demo(store, False)
    assert store.get(DEMO_ID)["isDeleted"] is True
