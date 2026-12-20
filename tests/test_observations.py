"""Adding, changing and deleting single observations, against a fake API (requests_mock)."""
from datetime import datetime, timezone

import pytest

SPORTING_EVENT_ID = "sporting-event-id-123"
VIDEO_ID = "video-id-123"
OBSERVATION_ID = "observation-id-1"
BASE = f"https://fake-url/sportingEvents/{SPORTING_EVENT_ID}/observations"


def observation_json(**overrides):
    return {
        "observationId": OBSERVATION_ID,
        "code": "SHOT",
        "attributes": {"result": "GOAL"},
        "clockId": "V1",
        "triggerTime": 10.0,
        "startTime": 10.0,
        "endTime": 15.0,
        "description": "Shot",
        **overrides,
    }


def sporting_event_json(with_video=True):
    return {
        "type": "training",
        "name": "Test Training",
        "sportingEventId": SPORTING_EVENT_ID,
        "clocks": {
            "live": {"clockId": "U1", "synchronizationPoints": []},
            **(
                {VIDEO_ID: {"clockId": "V1", "synchronizationPoints": []}}
                if with_video
                else {}
            ),
        },
        "videoIds": [VIDEO_ID] if with_video else [],
        "scheduledAt": "2022-01-01T10:00:00.000Z",
    }


@pytest.fixture
def sporting_event(current_team, requests_mock):
    requests_mock.get(
        f"https://fake-url/sportingEvents/{SPORTING_EVENT_ID}",
        json=sporting_event_json(),
    )
    return current_team.get_sporting_event(sporting_event_id=SPORTING_EVENT_ID)


def test_add_observation(sporting_event, requests_mock):
    post = requests_mock.post(f"{BASE}/V1", json=observation_json())

    observation = sporting_event.add_observation(
        "SHOT", 10.0, 15.0, description="Shot", attributes={"result": "GOAL"}
    )

    assert post.last_request.json() == {
        "code": "SHOT",
        "attributes": {"result": "GOAL"},
        "description": "Shot",
        "startTime": 10.0,
        "endTime": 15.0,
        "triggerTime": 10.0,
    }
    assert observation.observation_id == OBSERVATION_ID
    assert observation.code == "SHOT"


def test_add_observation_with_id(sporting_event, requests_mock):
    put = requests_mock.put(f"{BASE}/V1/my-id", json=observation_json())

    sporting_event.add_observation(
        "SHOT", 10.0, 15.0, trigger_time=12.0, observation_id="my-id"
    )

    body = put.last_request.json()
    assert body["triggerTime"] == 12.0
    assert body["attributes"] == {}
    assert body["description"] == ""


def test_add_observation_on_live_clock(current_team, requests_mock):
    requests_mock.get(
        f"https://fake-url/sportingEvents/{SPORTING_EVENT_ID}",
        json=sporting_event_json(with_video=False),
    )
    sporting_event = current_team.get_sporting_event(
        sporting_event_id=SPORTING_EVENT_ID
    )
    post = requests_mock.post(
        f"{BASE}/U1",
        json=observation_json(
            clockId="U1",
            startTime="2024-01-01T12:00:00.500000Z",
            endTime="2024-01-01T12:00:05.000000Z",
            triggerTime="2024-01-01T12:00:00.500000Z",
        ),
    )

    sporting_event.add_observation(
        "SHOT",
        datetime(2024, 1, 1, 12, 0, 0, 500000, tzinfo=timezone.utc),
        datetime(2024, 1, 1, 12, 0, 5, tzinfo=timezone.utc),
    )

    body = post.last_request.json()
    assert body["startTime"] == "2024-01-01T12:00:00.500000Z"
    assert body["endTime"] == "2024-01-01T12:00:05.000000Z"
    assert body["triggerTime"] == "2024-01-01T12:00:00.500000Z"


def test_update_observation(sporting_event, requests_mock):
    patch = requests_mock.patch(
        f"{BASE}/V1/{OBSERVATION_ID}", json=observation_json(description="New")
    )

    observation = sporting_event.update_observation(OBSERVATION_ID, description="New")

    # nothing but the description changes; without times no clock is sent
    assert patch.last_request.json() == {
        "code": None,
        "attributes": None,
        "description": "New",
        "clockId": None,
        "startTime": None,
        "endTime": None,
        "triggerTime": None,
    }
    assert observation.description == "New"


def test_update_observation_time_sends_clock(sporting_event, requests_mock):
    patch = requests_mock.patch(
        f"{BASE}/V1/{OBSERVATION_ID}", json=observation_json(endTime=20.0)
    )

    observation = sporting_event.update_observation(OBSERVATION_ID, end_time=20.0)

    body = patch.last_request.json()
    assert body["clockId"] == "V1"
    assert body["endTime"] == 20.0
    assert body["startTime"] is None
    assert observation.end_time == 20.0


def test_delete_observation(sporting_event, requests_mock):
    delete = requests_mock.delete(f"{BASE}/V1/{OBSERVATION_ID}", json="OK")

    sporting_event.delete_observation(OBSERVATION_ID)

    assert delete.called_once


def test_observation_update_and_delete(sporting_event, requests_mock):
    requests_mock.get(f"{BASE}/V1", json=[observation_json()])
    patch = requests_mock.patch(
        f"https://fake-url/observations/{OBSERVATION_ID}", json="OK"
    )
    delete = requests_mock.delete(
        f"https://fake-url/observations/{OBSERVATION_ID}", json="OK"
    )
    observation = sporting_event.get_observation_log()[0]

    observation.update(code="PASS", start_time=11.0)

    body = patch.last_request.json()
    assert body["code"] == "PASS"
    assert body["clockId"] == "V1"
    assert body["startTime"] == 11.0
    assert body["attributes"] is None
    assert observation.code == "PASS"
    assert observation.start_time == 11.0
    assert observation.end_time == 15.0
    assert observation.attributes == {"result": "GOAL"}

    observation.delete()
    assert delete.called_once


def test_observation_log_add_update_delete(sporting_event, requests_mock):
    requests_mock.get(f"{BASE}/V1", json=[observation_json()])
    post = requests_mock.post(
        f"{BASE}/V1", json=observation_json(observationId="new-id", code="PASS")
    )
    patch = requests_mock.patch(
        f"{BASE}/V1/new-id",
        json=observation_json(observationId="new-id", code="PASS", endTime=30.0),
    )
    delete = requests_mock.delete(f"{BASE}/V1/{OBSERVATION_ID}", json="OK")
    log = sporting_event.get_observation_log()

    added = log.add_observation("PASS", 20.0, 25.0)

    assert post.last_request.json()["startTime"] == 20.0
    assert [o.observation_id for o in log] == [OBSERVATION_ID, "new-id"]

    updated = log.update_observation(added, end_time=30.0)

    assert patch.last_request.json()["clockId"] == "V1"
    assert updated.end_time == 30.0
    assert log[1].end_time == 30.0

    log.delete_observation(OBSERVATION_ID)

    assert delete.called_once
    assert [o.observation_id for o in log] == ["new-id"]


def test_observation_log_uses_its_own_clock(sporting_event, requests_mock):
    requests_mock.get(f"{BASE}/U1", json=[])
    post = requests_mock.post(f"{BASE}/U1", json=observation_json(clockId="U1"))
    log = sporting_event.get_observation_log(clock_id="U1")

    log.add_observation(
        "SHOT", "2024-01-01T12:00:00.000000Z", "2024-01-01T12:00:05.000000Z"
    )

    assert post.called_once
