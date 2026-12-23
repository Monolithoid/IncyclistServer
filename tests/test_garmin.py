"""Every track here is made up."""
import io
import zipfile

import pytest
from garmin_personal_api import HttpError

from route_server.app import create_app
from route_server.fit import read_download
from route_server.garmin import is_outdoor_ride, public_id, sync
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


def zipped(name="1.gpx", content=GPX):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


def refusal(status):
    return HttpError(status_code=status, method="GET", url="u", response_text="secret-response")


class FakeGarmin:
    def __init__(self):
        self.activities = [
            {"activityId": 2, "activityName": "Ride", "activityType": ROAD,
             "startTimeLocal": "2026-05-01 10:00:00", "favorite": True},
            {"activityId": 3, "favorite": True, "activityType": {"typeKey": "indoor_cycling", "parentTypeId": 2}},
            {"activityId": 4, "favorite": True, "activityType": {"typeKey": "running", "parentTypeId": 1}},
        ]
        self.downloads = []

    def get(self, path, params):
        assert params["favorite"] == 1
        start = params["start"]
        return self.activities[start:start + 2]  # a short page is not the last one

    def download_activity(self, activity_id):
        self.downloads.append(activity_id)
        return zipped()


def run(client, store, at=1000.0):
    sync(client, store, pause=lambda _: None, now=lambda: at)


def ride(store, number=2):
    return public_id(store, number)


def test_reads_gpx_points():
    assert read_track(GPX)[::2] == [(45.0, 6.0, 500.0), (45.002, 6.0, None)]
    assert read_download(zipped()) == read_track(GPX)
    assert read_download(zipped("1.tcx")) == []


@pytest.mark.parametrize("key,parent,expected", [
    ("cycling", 17, True), ("gravel_cycling", 2, True), ("e_bike_mountain", 2, True),
    ("virtual_ride", 2, False), ("indoor_cycling", 2, False), ("running", 1, False),
])
def test_only_outdoor_rides(key, parent, expected):
    assert is_outdoor_ride({"activityType": {"typeKey": key, "parentTypeId": parent}}) is expected


def test_sync_adds_then_renames_then_removes(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    assert store.ids() == [ride(store)]
    assert "garmin-a2" not in store.ids()
    assert store.get(ride(store))["title"] == "Ride (2026-05-01)"

    client.activities[0]["activityName"] = "Renamed"
    run(client, store)
    assert client.downloads == [2]  # downloaded once
    assert store.get(ride(store))["version"] == 2

    client.activities = []
    run(client, store)
    assert not store.get(ride(store)).get("isDeleted")  # one odd answer
    run(client, store, at=2000)
    assert "Ride" not in str(store.descriptions())
    assert "points" not in store.get(ride(store))  # the track is erased

    statuses = []
    create_app(store)({"REQUEST_METHOD": "GET", "PATH_INFO": "/" + ride(store)},
                      lambda status, headers: statuses.append(status))
    assert statuses == ["404 Not Found"]


def test_unexpected_answer_deletes_nothing(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    client.get = lambda *_, **__: None
    with pytest.raises(ValueError):
        run(client, store)
    assert not store.get(ride(store)).get("isDeleted")


def test_index_is_rebuilt_for_older_data(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    run(client, store)
    for path in store.index.glob("*.json"):
        path.unlink()
    assert [route["id"] for route in store.descriptions()] == [ride(store)]


@pytest.mark.parametrize("status,stops", [(404, False), (500, False), (401, True), (429, True)])
def test_only_a_refusal_stops_the_sync(tmp_path, status, stops):
    client, store = FakeGarmin(), Store(tmp_path)

    def fail(activity_id):
        raise refusal(status)

    client.download_activity = fail
    if stops:
        with pytest.raises(HttpError):
            run(client, store)
    else:
        run(client, store)
    assert store.ids() == []


@pytest.mark.parametrize("content", [b"not a zip", zipped("1.fit", b"not a fit"),
                                     zipped(content=b"<gpx/>")])
def test_unusable_file_is_fetched_once(tmp_path, content):
    client, store = FakeGarmin(), Store(tmp_path)
    client.download_activity = lambda number: client.downloads.append(number) or content
    run(client, store)
    run(client, store)
    assert client.downloads == [2]


def test_backs_off_after_errors_and_waits_between_runs(tmp_path, caplog):
    store, calls, clock = Store(tmp_path), [], [1000.0]

    def attempt(fail, key="key"):
        def fake_sync(client, store):
            calls.append(clock[0])
            if fail:
                raise refusal(401)
        run_once(store, tmp_path, key, 15, now=lambda: clock[0],
                 connect=lambda *_: None, sync=fake_sync)

    attempt(False, key="")
    assert calls == []  # no key, no call
    attempt(True)
    assert read_state(tmp_path)["next"] == 1000 + 15 * 60
    attempt(True)
    assert len(calls) == 1  # too early
    clock[0] += 15 * 60
    attempt(True)
    assert read_state(tmp_path)["next"] == clock[0] + 30 * 60
    attempt(False, key="renewed")  # not held back by the old key's failures
    assert read_state(tmp_path)["failures"] == 0
    assert "secret-response" not in caplog.text


def test_a_ride_that_is_not_a_favorite_is_ignored(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    client.activities[0]["favorite"] = False
    run(client, store)
    assert store.ids() == []
    assert client.downloads == []


def favorites(count):
    return [{"activityId": number, "activityType": ROAD, "favorite": True,
             "startTimeLocal": "2026-05-01"} for number in range(1, count + 1)]


@pytest.mark.parametrize("flag", [None, "yes"])
def test_nothing_is_published_without_an_explicit_favorite(tmp_path, flag):
    client, store = FakeGarmin(), Store(tmp_path)
    for activity in client.activities:
        activity["favorite"] = flag
    with pytest.raises(ValueError):
        run(client, store)
    assert store.ids() == []


def test_missing_files_do_not_block_removals(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    client.activities = favorites(6)

    def download(number):
        if number > 3:
            raise refusal(404)
        return zipped()

    client.download_activity = download
    run(client, store)
    client.activities = client.activities[1:]
    for at in (2000, 3000):
        run(client, store, at=at)
    assert store.get(ride(store, 1))["isDeleted"]


def test_a_broken_file_does_not_block_the_others_and_is_retried(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    client.activities = favorites(2)
    broken = {1: zipped("1.gpx", b"<gpx><trkpt/></gpx>"), 2: zipped()}
    client.download_activity = lambda number: client.downloads.append(number) or broken[number]
    run(client, store)
    assert store.ids() == [ride(store, 2)]
    run(client, store, at=2000)
    assert client.downloads == [1, 2]
    broken[1] = zipped()
    run(client, store, at=1000 + 25 * 3600)
    assert len(store.ids()) == 2


def test_most_rides_vanishing_is_believed_after_a_day_only(tmp_path):
    client, store = FakeGarmin(), Store(tmp_path)
    client.activities = favorites(8)
    run(client, store)
    client.activities = []
    for at in (2000, 3000):
        run(client, store, at=at)
    assert not any(route.get("isDeleted") for route in store.descriptions())
    run(client, store, at=2000 + 24 * 3600)
    assert all(route["isDeleted"] for route in store.descriptions())


def test_gpx_values_that_are_not_numbers_are_dropped():
    content = (b'<gpx><trkpt lat="nan" lon="6"/><trkpt lat="45" lon="6">'
               b"<ele>NaN</ele></trkpt></gpx>")
    assert read_track(content) == [(45.0, 6.0, None)]
