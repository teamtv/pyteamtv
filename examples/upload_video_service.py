"""Upload a video file to an existing sportingEvent through TeamTV's upload service.

    TEAMTV_API_TOKEN=... python examples/upload_video_service.py "<team name>" <sportingEventId> video.mp4

The video appears on the match at once (state new) and is processed after the upload; this prints the video.
Run it again after an interruption: it continues the upload (state in ~/.cache/pyteamtv/uploads/).
"""
import logging
import sys
from os import environ

from dotenv import load_dotenv

from pyteamtv import TeamTVUser


def main():
    logging.basicConfig(level=logging.INFO)
    load_dotenv()
    team_name, sporting_event_id, video_file = sys.argv[1:4]

    api = TeamTVUser(jwt_token=environ["TEAMTV_API_TOKEN"])
    team = api.get_team(team_name)
    sporting_event = team.get_sporting_event(sporting_event_id)
    print(f"SportingEvent: {sporting_event} - {sporting_event.sporting_event_id}")

    data_sporting_event_id = None
    original = sporting_event.original
    if original:
        # an exchange match: the video goes on the original, the data (live tagging) stays on this copy
        print(f"Original: {original} - {original.sporting_event_id}")
        data_sporting_event_id, sporting_event = (
            sporting_event.sporting_event_id,
            original,
        )

    video = sporting_event.upload_video(
        video_file,
        data_sporting_event_id=data_sporting_event_id,
        resume_if_exists=True,
        tags={"upload": video_file},
    )
    print(video)


if __name__ == "__main__":
    main()
