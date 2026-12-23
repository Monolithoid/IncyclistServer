"""Every track here is made up."""
from datetime import date

import pytest
from garminconnect import GarminConnectConnectionError, GarminConnectNotFoundError

from route_server.app import create_app
from route_server.garmin import is_outdoor_ride, public_id, sync, token_dir
from route_server.login import save_token
from route_server.gpx import read_track
from route_server.store import Store
from route_server.sync import read_state, run_once

GPX = b"""<?xml version="1.0"?>
<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>
<trkpt lat="45.0" lon="6.0"><ele>500</ele></trkpt>
<trkpt lat="45.001" lon="6.0"><ele>505</ele></trkpt>
<trkpt lat="45.002" lon="6.0"/>
</trkseg></trk></gpx>"""

ROAD = {"typeKey": "road_biking", "parentTypeId": 2}


class FakeGarmin:
    def __init__(self):
        self.courses = [{"courseId": 1, "courseName": "Col"}]
        self.activities = [
            {"activityId": 2, "activityName": "Ride", "activityType": ROAD,
             "startTimeLocal": "2026-05-01 10:00:00"},
            {"activityId": 3, "activityType": {"typeKey": "indoor_cycling", "parentTypeId": 2}},
            {"activityId": 4, "activityType": {"typeKey": "running", "parentTypeId": 1}},
        ]
        self.downloads = []

    def get_courses(self):
        return self.courses

    def download_course(self, course_id, fmt):
        self.downloads.append(("course", course_id))
        return GPX

    def get_activities_by_date(self, start, end):
        return self.activities

    def download_activity(self, activity_id, dl_fmt):
        self.downloads.append(("ride", activity_id))
        return GPX


def run(client, store):
    sync(client, store, pause=lambda _: None, today=date(2026, 6, 1))


def ride(store, number=2):
    return public_id(store, "garmin-a", number)


def course(store, number=1):
    return public_id(store, "garmin-c", number)


def test_reads_gpx_points():
    assert read_track(GPX)[::2] == [(45.0, 6.0, 500.0), (45.002, 6.0, None)]


@pytest.mark.parametrize("key,parent,expected", [
    ("cycling", 17, True), ("gravel_cycling", 2, True), ("e_bike_mountain", 2, True),
    ("virtual_ride", 2, False), ("indoor_cycling", 2, False), ("running", 1, False),
])
def test_only_outdoor_rides(key, parent, expected):
    assert is_outdoor_ride({"activityType": {"typeKey": key, "parentTypeId": parent}}) is expected


def test_sync_adds_then_updates_then_removes(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    assert store.ids() == [ride(store), course(store)]
    assert "garmin-a2" not in store.ids()
    assert store.get(ride(store))["title"] == "Ride (2026-05-01)"

    client.downloads.clear()
    client.activities[0]["activityName"] = "Renamed"
    run(client, store)
    assert client.downloads == [("course", 1)]  # rides are downloaded once
    assert store.get(ride(store))["version"] == 2
    assert store.get(course(store))["version"] == 1

    client.courses, client.activities = [], []
    run(client, store)
    assert not any(route.get("isDeleted") for route in store.descriptions())  # one odd answer
    run(client, store)
    assert "Ride" not in str(store.descriptions())
    assert all(route["isDeleted"] for route in store.descriptions())
    assert "points" not in store.get(ride(store))  # the track is erased


def test_deleted_route_has_no_detail(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    store.delete(ride(store))
    statuses = []
    create_app(store)({"REQUEST_METHOD": "GET", "PATH_INFO": "/" + ride(store)},
                      lambda status, headers: statuses.append(status))
    assert statuses == ["404 Not Found"]


def test_unexpected_answer_deletes_nothing(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    client.courses = {"message": "nope"}
    with pytest.raises(ValueError):
        run(client, store)
    assert not store.get(course(store)).get("isDeleted")


def test_index_is_rebuilt_for_older_data(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    for path in store.index.glob("*.json"):
        path.unlink()
    assert [route["id"] for route in store.descriptions()] == [ride(store), course(store)]


def test_backs_off_after_errors_and_waits_between_runs(tmp_path, caplog):
    store, calls, clock = Store(tmp_path), [], [1000.0]

    def attempt(fail):
        def fake_sync(client, store):
            calls.append(clock[0])
            if fail:
                raise RuntimeError("secret-token-in-message")
        run_once(store, tmp_path, 6, now=lambda: clock[0],
                 connect=lambda _: None, sync=fake_sync)

    attempt(False)
    assert calls == []  # no token, no call
    token_dir(tmp_path).mkdir()
    (token_dir(tmp_path) / "garmin_tokens.json").write_text("{}")

    attempt(True)
    assert read_state(tmp_path) == {"next": 1000 + 6 * 3600, "failures": 1}
    attempt(True)
    assert len(calls) == 1  # too early
    clock[0] += 6 * 3600
    attempt(True)
    assert read_state(tmp_path)["next"] == clock[0] + 12 * 3600
    clock[0] += 12 * 3600
    attempt(False)
    assert read_state(tmp_path)["failures"] == 0
    assert "secret-token" not in caplog.text


def test_one_broken_course_does_not_block_the_rest(tmp_path):
    class Broken(FakeGarmin):
        def download_course(self, course_id, fmt):
            raise GarminConnectNotFoundError("gone")

    store = Store(tmp_path)
    run(Broken(), store)
    assert store.ids() == [ride(store)]


def test_refusal_stops_the_sync(tmp_path):
    class Refused(FakeGarmin):
        def download_course(self, course_id, fmt):
            raise GarminConnectConnectionError("403")

    client = Refused()
    with pytest.raises(GarminConnectConnectionError):
        run(client, Store(tmp_path))
    assert client.downloads == []


def test_ride_without_track_is_fetched_once(tmp_path):
    class Empty(FakeGarmin):
        def download_activity(self, activity_id, dl_fmt):
            self.downloads.append(("ride", activity_id))
            return b"<gpx/>"

    client, store = Empty(), Store(tmp_path)
    run(client, store)
    run(client, store)
    assert client.downloads.count(("ride", 2)) == 1


def test_login_without_reusable_token_fails(tmp_path):
    class Client:
        class client:
            di_token = di_refresh_token = None

    with pytest.raises(SystemExit):
        save_token(Client, tmp_path)
