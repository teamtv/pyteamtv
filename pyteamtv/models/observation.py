from datetime import datetime, timezone
from typing import Optional, TypedDict, Union

from .teamtv_object import TeamTVObject

Time = Union[float, str, datetime]


def format_time(time: Optional[Time]):
    """A time as the API takes it: seconds on a video clock, or (on the live clock `U1`) a UTC timestamp
    like 2024-01-01T12:00:00.000000Z. A datetime is formatted as such; anything else is sent as is.
    """
    if isinstance(time, datetime):
        if time.tzinfo is not None:
            time = time.astimezone(timezone.utc)
        return time.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return time


class Observation(TeamTVObject):
    @property
    def observation_id(self) -> str:
        return self._observation_id

    @property
    def start_time(self) -> float:
        return self._start_time

    @property
    def trigger_time(self) -> float:
        return self._trigger_time

    @property
    def end_time(self) -> float:
        return self._end_time

    @property
    def code(self) -> str:
        return self._code

    @property
    def clock_id(self) -> str:
        return self._clock_id

    @property
    def description(self) -> str:
        return self._description

    @property
    def attributes(self) -> dict:
        return self._attributes

    def update(
        self,
        code: Optional[str] = None,
        attributes: Optional[dict] = None,
        description: Optional[str] = None,
        start_time: Optional[Time] = None,
        end_time: Optional[Time] = None,
        trigger_time: Optional[Time] = None,
    ):
        """Change this observation; only what is passed is changed. `attributes` replaces all attributes.
        Times are on this observation's clock (`clock_id`)."""
        body = update_body(
            code,
            attributes,
            description,
            start_time,
            end_time,
            trigger_time,
            self._clock_id,
        )
        self._requester.request("PATCH", f"/observations/{self._observation_id}", body)

        for key in ("code", "attributes", "description"):
            if body[key] is not None:
                setattr(self, f"_{key}", body[key])
        if start_time is not None:
            self._start_time = start_time
        if end_time is not None:
            self._end_time = end_time
        if trigger_time is not None:
            self._trigger_time = trigger_time

    def delete(self):
        self._requester.request("DELETE", f"/observations/{self._observation_id}")

    def __repr__(self):
        return (
            f"<Observation id={self._observation_id} code={self._code} "
            f"start_time={self._start_time} end_time={self._end_time}>"
        )

    def _use_attributes(self, attributes: dict):
        self._observation_id = attributes["observationId"]
        self._start_time = attributes["startTime"]
        self._trigger_time = attributes["triggerTime"]
        self._end_time = attributes["endTime"]
        self._code = attributes["code"]
        self._attributes = attributes["attributes"] or dict()
        self._description = attributes["description"]
        self._clock_id = attributes["clockId"]

        super()._use_attributes(attributes)


def update_body(
    code, attributes, description, start_time, end_time, trigger_time, clock_id
) -> dict:
    """The body of an observation PATCH. The API changes what is not null, and changes times only when
    `clockId` is sent with them (the clock they are on)."""
    has_time = any(t is not None for t in (start_time, end_time, trigger_time))
    return {
        "code": code,
        "attributes": attributes,
        "description": description,
        "clockId": clock_id if has_time else None,
        "startTime": format_time(start_time),
        "endTime": format_time(end_time),
        "triggerTime": format_time(trigger_time),
    }


class DictObservation(TypedDict):
    startTime: Union[str, float]
    triggerTime: Union[str, float]
    endTime: Union[str, float]
    code: str
    description: str
    attributes: dict
