"""Socket.IO room names.

Used by the signals that emit (voting/signals.py, checkin/signals.py) and by
the join check in socket_rooms.py. A new room needs a member here and an entry
in socket_rooms._ROOM_CHECKS.

The member frontend has its own copy of these names.
"""

from enum import StrEnum


class Room(StrEnum):
    MEETING_VOTES = "meeting_votes"
    MEETING_SPEAKER = "meeting_speaker"
    MEETING_ATTENDANTS = "meeting_attendants"
    EVENT_DOORKEEPERS = "event_doorkeepers"


def room_name(room: Room, object_id: int) -> str:
    """The room for one meeting or event, such as ``meeting_votes_12``."""
    return f"{room.value}_{object_id}"
