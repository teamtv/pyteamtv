"""upload_video through the upload service, against a fake one (requests_mock)."""
import json
import os

import pytest

from pyteamtv.exceptions import InputError
from pyteamtv.infra.chunked_upload import UploadError

SERVICE = "https://upload.example"
SPORTING_EVENT_ID = "sporting-event-id-123"
VIDEO_ID = "video-id-123"


@pytest.fixture
def sporting_event(current_team, requests_mock):
    requests_mock.get(
        f"https://fake-url/sportingEvents/{SPORTING_EVENT_ID}",
        json={
            "type": "training",
            "name": "Test Training",
            "sportingEventId": SPORTING_EVENT_ID,
            "clocks": {},
            "videoIds": [VIDEO_ID],
            "scheduledAt": "2022-01-01T10:00:00.000Z",
        },
    )
    requests_mock.get(
        "https://fake-url/users/me/services", json={"video": {"url": SERVICE + "/"}}
    )
    requests_mock.get(
        f"https://fake-url/videos/{VIDEO_ID}",
        json={"videoId": VIDEO_ID, "state": "new", "parts": []},
    )
    requests_mock.get("https://fake-url/videos", json=[])  # no video with the tags yet
    return current_team.get_sporting_event(sporting_event_id=SPORTING_EVENT_ID)


def fake_service(requests_mock, size, parts_answers, complete_answers=None):
    half = size // 2
    ranges = [(1, 0, half), (2, half, size)]
    for n, _, _ in ranges:
        requests_mock.put(f"https://storage.example/part{n}", status_code=200)
    create = requests_mock.post(
        f"{SERVICE}/uploads",
        status_code=201,
        json={
            "uploadId": "u1",
            "secret": "s1",
            "files": [{"fileId": "f1", "size": size, "parts": 2}],
        },
    )
    answers = []
    for handed, uploaded in parts_answers:
        answers.append(
            {
                "json": {
                    "parts": [
                        {
                            "n": n,
                            "start": a,
                            "end": b,
                            "url": f"https://storage.example/part{n}",
                        }
                        for n, a, b in ranges
                        if n in handed
                    ],
                    "uploaded": uploaded,
                    "total": 2,
                }
            }
        )
    parts = requests_mock.post(f"{SERVICE}/uploads/u1/parts", answers)
    complete = requests_mock.post(
        f"{SERVICE}/uploads/u1/complete",
        complete_answers or [{"json": {"done": True}}],
    )
    requests_mock.get(
        f"{SERVICE}/uploads/u1",
        json={
            "videoId": VIDEO_ID,
        },
    )
    return create, parts, complete


def puts(requests_mock):
    return [r for r in requests_mock.request_history if r.method == "PUT"]


def test_a_new_upload_goes_up_in_parts(sporting_event, test_mp4, requests_mock):
    size = os.path.getsize(test_mp4)
    create, parts, complete = fake_service(
        requests_mock, size, [({1, 2}, 0), (set(), 2)]
    )

    video = sporting_event.upload_video(test_mp4, retry_delay=0)

    assert video.video_id == VIDEO_ID
    assert create.last_request.json() == {
        "workflow": "standard",
        "apiBase": "https://fake-url",
        "resourceGroupId": "1234-1234-1234",
        "tenantId": "nl_soccer_test",
        "sportingEventId": SPORTING_EVENT_ID,
        "files": [{"name": "test.mp4", "size": size}],
    }
    assert create.last_request.headers["Authorization"].startswith("Bearer ")
    assert sorted(len(r.body) for r in puts(requests_mock)) == sorted(
        [size // 2, size - size // 2]
    )
    assert (
        "Authorization" not in puts(requests_mock)[0].headers
    )  # part uploads carry no credentials
    assert parts.request_history[0].json() == {"secret": "s1", "fileId": "f1"}
    assert complete.last_request.json() == {"secret": "s1", "fileId": "f1"}


def test_the_address_may_come_from_the_environment(
    sporting_event, test_mp4, requests_mock, monkeypatch
):
    monkeypatch.setenv("TEAMTV_VIDEO_SERVICE_URL", SERVICE)
    create, _, _ = fake_service(
        requests_mock, os.path.getsize(test_mp4), [({1, 2}, 0), (set(), 2)]
    )

    assert sporting_event.upload_video(test_mp4, retry_delay=0).video_id == VIDEO_ID
    assert create.called
    assert not any(
        r.url.endswith("/users/me/services") for r in requests_mock.request_history
    )


def test_an_existing_video_with_the_tags_and_a_complete_upload_is_returned(
    sporting_event, test_mp4, requests_mock
):
    tags = {"output_key": "main"}
    requests_mock.get(
        "https://fake-url/videos",
        json=[{"videoId": VIDEO_ID, "state": "ready", "tags": tags, "parts": []}],
    )

    video = sporting_event.upload_video(test_mp4, resume_if_exists=True, tags=tags)

    assert video.video_id == VIDEO_ID
    assert not any(r.url.startswith(SERVICE) for r in requests_mock.request_history)


def test_an_existing_video_without_a_file_gets_the_upload(
    sporting_event, test_mp4, requests_mock, tmp_path
):
    """The video of a livestream (create_livestream): new, without parts; the upload becomes its file."""
    tags = {"output_key": "main"}
    requests_mock.get(
        "https://fake-url/videos",
        json=[{"videoId": VIDEO_ID, "state": "new", "tags": tags, "parts": []}],
    )
    create, _, _ = fake_service(
        requests_mock, os.path.getsize(test_mp4), [({1, 2}, 0), (set(), 2)]
    )

    video = sporting_event.upload_video(
        test_mp4,
        resume_if_exists=True,
        tags=tags,
        description="Camera",
        skip_transcoding=True,
        state_file=str(tmp_path / "state.json"),
        retry_delay=0,
    )

    assert video.video_id == VIDEO_ID
    body = create.last_request.json()
    assert (body["videoId"], body["skipTranscoding"]) == (VIDEO_ID, True)
    assert "tags" not in body and "description" not in body  # the video keeps its own


def test_tags_description_and_skip_transcoding_go_on_the_new_video(
    sporting_event, test_mp4, requests_mock
):
    create, _, _ = fake_service(
        requests_mock, os.path.getsize(test_mp4), [({1, 2}, 0), (set(), 2)]
    )

    sporting_event.upload_video(
        test_mp4,
        tags={"output_key": "main"},
        description="Camera",
        skip_transcoding=True,
        retry_delay=0,
    )

    body = create.last_request.json()
    assert (body["tags"], body["description"], body["skipTranscoding"]) == (
        {"output_key": "main"},
        "Camera",
        True,
    )
    assert "videoId" not in body


def test_a_continued_upload_does_not_look_for_a_video_by_tags(
    sporting_event, test_mp4, requests_mock, tmp_path
):
    """Its own video (with the tags) shows as new until it is processed: the state file wins."""
    size = os.path.getsize(test_mp4)
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "uploadId": "u1",
                "secret": "s1",
                "sportingEventId": SPORTING_EVENT_ID,
                "files": [
                    {
                        "path": os.path.abspath(test_mp4),
                        "size": size,
                        "fileId": "f1",
                        "parts": 2,
                        "complete": True,
                    }
                ],
            }
        )
    )
    tags = {"output_key": "main"}
    requests_mock.get(
        "https://fake-url/videos",
        json=[{"videoId": VIDEO_ID, "state": "new", "tags": tags, "parts": []}],
    )
    create, parts, _ = fake_service(requests_mock, size, [])

    video = sporting_event.upload_video(
        test_mp4, resume_if_exists=True, tags=tags, state_file=str(state_file)
    )

    assert video.video_id == VIDEO_ID
    assert not create.called and not parts.called


def test_an_interrupted_upload_continues_from_its_state_file(
    sporting_event, test_mp4, requests_mock, tmp_path
):
    size = os.path.getsize(test_mp4)
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "uploadId": "u1",
                "secret": "s1",
                "sportingEventId": SPORTING_EVENT_ID,
                "files": [
                    {
                        "path": os.path.abspath(test_mp4),
                        "size": size,
                        "fileId": "f1",
                        "parts": 2,
                    }
                ],
            }
        )
    )
    # part 1 arrived before the interruption; part 2 was handed out but never arrived
    create, parts, _ = fake_service(requests_mock, size, [({2}, 1), (set(), 2)])

    sporting_event.upload_video(
        test_mp4,
        resume_if_exists=True,
        tags={"output_key": "main"},
        state_file=str(state_file),
        retry_delay=0,
    )

    assert not create.called
    assert parts.request_history[0].json() == {
        "secret": "s1",
        "fileId": "f1",
        "reissue": True,
    }
    assert [len(r.body) for r in puts(requests_mock)] == [size - size // 2]
    assert json.loads(state_file.read_text())["files"][0]["complete"] is True


def test_parts_missing_at_completion_are_uploaded_again(
    sporting_event, test_mp4, requests_mock
):
    size = os.path.getsize(test_mp4)
    fake_service(
        requests_mock,
        size,
        [({1, 2}, 0), (set(), 2), ({2}, 1), (set(), 2)],
        complete_answers=[
            {"status_code": 409, "json": {"missing": [2]}},
            {"json": {"done": True}},
        ],
    )

    sporting_event.upload_video(test_mp4, retry_delay=0)

    assert len(puts(requests_mock)) == 3


def test_resuming_needs_tags(sporting_event, test_mp4):
    with pytest.raises(InputError, match="you must pass `tags`"):
        sporting_event.upload_video(test_mp4, resume_if_exists=True)


def test_without_an_upload_service_there_is_no_upload(
    sporting_event, test_mp4, requests_mock
):
    requests_mock.get(
        "https://fake-url/users/me/services", json={"notifications": {"url": "x"}}
    )

    with pytest.raises(UploadError, match="No upload service"):
        sporting_event.upload_video(test_mp4)
