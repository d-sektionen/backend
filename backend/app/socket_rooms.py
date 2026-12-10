"""Which Socket.IO rooms a user may join.

Every room mirrors the read permission of the REST endpoint that serves the
same data, so a socket never shows more than the API would.
"""

import re

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType

from ..checkin.models import EventBase
from ..voting.access import can_follow_speakers, can_follow_votes
from ..voting.models import Meeting
from .rooms import Room

ROOM_PATTERN = re.compile(rf"({'|'.join(map(re.escape, Room))})_([1-9][0-9]{{0,9}})")


def _meeting_attendants(user, meeting_id):
    # AttendantViewSet: FixedDjangoModelPermissions on GET.
    return (
        user.has_perm("voting.view_attendant")
        and Meeting.objects.filter(pk=meeting_id).exists()
    )


def _event_doorkeepers(user, event_id):
    # DoorkeeperPermission on GET with an event_id.
    try:
        event = EventBase.objects.get_subclass(pk=event_id)
    except EventBase.DoesNotExist:
        return False
    event_type = ContentType.objects.get_for_model(event)
    return user.has_perms(
        [
            "checkin.view_doorkeeper",
            f"{event_type.app_label}.view_{event_type.model}",
        ]
    )


_ROOM_CHECKS = {
    Room.MEETING_VOTES: can_follow_votes,
    Room.MEETING_SPEAKER: can_follow_speakers,
    Room.MEETING_ATTENDANTS: _meeting_attendants,
    Room.EVENT_DOORKEEPERS: _event_doorkeepers,
}


def may_join(user_id, room):
    """Whether the user with user_id may join room. Unknown rooms are denied."""
    match = ROOM_PATTERN.fullmatch(room)
    if match is None:
        return False
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return False
    kind, object_id = match.groups()
    try:
        room_kind = Room(kind)
    except ValueError:
        return False
    return _ROOM_CHECKS[room_kind](user, int(object_id))
