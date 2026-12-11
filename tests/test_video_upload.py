import os.path


class TestLivestream:
    def test_create_livestream(self, current_team, test_mp4, requests_mock):
        """create_livestream creates a video without files, with the livestream."""
        sporting_event_id = "sporting-event-id-123"
        tags = {"output_key": "main"}
        video_id = "video-id-123"

        requests_mock.get(
            f"https://fake-url/sportingEvents/{sporting_event_id}",
            json={
                "type": "training",
                "name": "Test Training",
                "sportingEventId": sporting_event_id,
                "clocks": {},
                # This isn't correct but since the SportingEvent is cached in pyteamtv we need to pass
                # the video id already. Otherwise it will be filtered out in sportingEvent.get_videos()
                "videoIds": [video_id],
                "scheduledAt": "2022-01-01T10:00:00.000Z",
            },
        )

        sporting_event = current_team.get_sporting_event(
            sporting_event_id=sporting_event_id
        )

        adapter = requests_mock.post(
            f"https://fake-url/sportingEvents/{sporting_event_id}/initVideoUpload",
            json=video_id,
        )
        file_size = os.path.getsize(test_mp4)
        requests_mock.get(
            f"https://fake-url/videos",
            [
                # Before we create the livestream
                {"json": []},
                # When livestream is created but no part is added yet
                {
                    "json": [
                        {
                            "videoId": video_id,
                            "state": "new",
                            "tags": tags,
                            "parts": [],
                        }
                    ]
                },
                # When the video part is added
                {
                    "json": [
                        {
                            "videoId": video_id,
                            "state": "new",
                            "tags": tags,
                            "parts": [
                                {
                                    "fileSize": file_size,
                                    "state": "new",
                                    "tusUploadUrl": "https://upload-url/random-url",
                                }
                            ],
                        }
                    ]
                },
            ],
        )

        requests_mock.get(
            f"https://fake-url/videos/{video_id}",
            [
                # When only the livestream is created
                {
                    "json": {
                        "videoId": video_id,
                        "state": "new",
                        "livestream": {"url": "https://some-url/1231232/main.m3u8"},
                        "parts": [],
                    }
                },
                # When VideoPart is added
                {
                    "json": {
                        "videoId": video_id,
                        "state": "new",
                        "livestream": {"url": "https://some-url/1231232/main.m3u8"},
                        "parts": [
                            {
                                "fileSize": file_size,
                                "state": "new",
                                "tusUploadUrl": "https://upload-url/random-url",
                            }
                        ],
                    }
                },
            ],
        )

        video_livestream = sporting_event.create_livestream(
            livestream={"url": "https://some-url/1231232/main.m3u8"},
            description="Test Training",
            tags=tags,
        )
        assert video_livestream.video_id == video_id
        assert not video_livestream.is_upload_completed

        assert adapter.last_request.json() == {
            "description": "Test Training",
            "files": [],
            "livestream": {"url": "https://some-url/1231232/main.m3u8"},
            "skipTranscoding": False,
            "tags": {"output_key": "main"},
        }


def test_an_upload_is_complete_once_the_video_is_processed_or_its_parts_are_uploaded(
    requester,
):
    from pyteamtv.models.video import Video

    def video(state, parts):
        return Video(requester, {"videoId": "v", "state": state, "parts": parts})

    assert not video("new", []).is_upload_completed
    assert video("encoding", []).is_upload_completed
    assert video("ready", []).is_upload_completed
    assert not video("failed", []).is_upload_completed
    assert video("new", [{"state": "upload-success"}]).is_upload_completed
    assert not video("new", [{"state": "new"}]).is_upload_completed
