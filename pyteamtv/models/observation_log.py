from typing import Optional, Type, Union, TYPE_CHECKING

if TYPE_CHECKING:
    from pyteamtv.models.sporting_event import SportingEvent

from pyteamtv.infra.requester import Requester
from pyteamtv.models.list import List
from pyteamtv.models.observation import Observation, Time


class ObservationLog(List[Observation]):
    def __init__(
        self,
        content_class: Type[Observation],
        requester: Requester,
        method: str,
        url: str,
        clock_id: str,
        sporting_event: "SportingEvent",
    ):
        super().__init__(content_class, requester, method, url)
        self._clock_id = clock_id
        self._sporting_event = sporting_event

    @property
    def sporting_event(self):
        return self._sporting_event

    @property
    def clock_id(self) -> str:
        return self._clock_id

    def add_observation(
        self,
        code: str,
        start_time: Time,
        end_time: Time,
        description: str = "",
        attributes: Optional[dict] = None,
        trigger_time: Optional[Time] = None,
        observation_id: Optional[str] = None,
    ) -> Observation:
        """Add a single observation to the sportingEvent and to this log, and return it.

        The times are on this log's clock (`clock_id`): seconds into the video, or on the live clock `U1`
        a datetime (or UTC timestamp string). `trigger_time` defaults to `start_time`. Pass
        `observation_id` to choose the id yourself.
        """
        observation = self._sporting_event.add_observation(
            code,
            start_time,
            end_time,
            description=description,
            attributes=attributes,
            trigger_time=trigger_time,
            clock_id=self._clock_id,
            observation_id=observation_id,
        )
        self._items.append(observation)
        return observation

    def update_observation(
        self,
        observation: Union[Observation, str],
        code: Optional[str] = None,
        attributes: Optional[dict] = None,
        description: Optional[str] = None,
        start_time: Optional[Time] = None,
        end_time: Optional[Time] = None,
        trigger_time: Optional[Time] = None,
    ) -> Observation:
        """Change a single observation (the observation or its id) and return the changed one, which also
        replaces it in this log. Only what is passed is changed; `attributes` replaces all attributes.
        Times are on this log's clock."""
        observation_id = _observation_id(observation)
        updated = self._sporting_event.update_observation(
            observation_id,
            code=code,
            attributes=attributes,
            description=description,
            start_time=start_time,
            end_time=end_time,
            trigger_time=trigger_time,
            clock_id=self._clock_id,
        )
        for i, item in enumerate(self._items):
            if item.observation_id == observation_id:
                self._items[i] = updated
        return updated

    def delete_observation(self, observation: Union[Observation, str]):
        """Delete a single observation (the observation or its id) from the sportingEvent and this log."""
        observation_id = _observation_id(observation)
        self._sporting_event.delete_observation(observation_id)
        self._items = [
            item for item in self._items if item.observation_id != observation_id
        ]

    def get_mapping_stats(self):
        stats = dict(success=0, failed=0)
        for observation in self:
            if observation.clock_id == self._clock_id:
                stats["success"] += 1
            else:
                stats["failed"] += 1
        return stats


def _observation_id(observation: Union[Observation, str]) -> str:
    if isinstance(observation, Observation):
        return observation.observation_id
    return observation
