import asyncio
import time
from unittest.mock import AsyncMock, patch

from django.contrib.auth.models import Permission
from django.test import SimpleTestCase

from backend.account.tests.factories import UserFactory
from backend.account.tests.utils import AuthenticatedTestCase
from backend.app.rooms import Room, room_name
from backend.app.socket_rooms import ROOM_PATTERN, _ROOM_CHECKS, may_join
from backend.app.sockets import MAX_ROOMS_PER_CONNECTION, join, leave
from backend.attendance.models import Occurrence
from backend.voting.tests.factories import AttendantFactory, MeetingFactory


def _permission(name):
    app_label, codename = name.split(".")
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


def _room(room, obj):
    """The room name for a meeting or event instance."""
    return room_name(room, obj.pk)


MEETING_ROOMS = (
    Room.MEETING_VOTES,
    Room.MEETING_SPEAKER,
    Room.MEETING_ATTENDANTS,
)

VOTES_ROOM = room_name(Room.MEETING_VOTES, 1)
SPEAKER_ROOM = room_name(Room.MEETING_SPEAKER, 1)


class RoomRegistryTests(SimpleTestCase):
    def test_every_room_kind_has_a_permission_check(self):
        self.assertEqual(set(Room), set(_ROOM_CHECKS))

    def test_emitted_rooms_match_the_join_pattern(self):
        for room in Room:
            name = room_name(room, 1)
            self.assertIsNotNone(ROOM_PATTERN.fullmatch(name), name)


class MayJoinMeetingRoomsTests(AuthenticatedTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.closed = MeetingFactory.create(open_attendance=False)
        cls.open = MeetingFactory.create(open_attendance=True)
        cls.archived = MeetingFactory.create(open_attendance=True, archived=True)
        cls.guest = UserFactory.create()
        AttendantFactory.create(meeting=cls.closed, user=cls.guest)
        AttendantFactory.create(meeting=cls.archived, user=cls.guest)

    def test_closed_meeting_is_denied_as_non_member(self):
        for kind in MEETING_ROOMS:
            room = _room(kind, self.closed)
            self.assertFalse(may_join(self.non_member.pk, room), room)

    def test_closed_meeting_is_denied_as_member(self):
        for kind in MEETING_ROOMS:
            room = _room(kind, self.closed)
            self.assertFalse(may_join(self.member.pk, room), room)

    def test_attendant_may_follow_votes_and_speakers_but_not_attendants(self):
        self.assertTrue(may_join(self.guest.pk, _room(Room.MEETING_VOTES, self.closed)))
        self.assertTrue(
            may_join(self.guest.pk, _room(Room.MEETING_SPEAKER, self.closed))
        )
        self.assertFalse(
            may_join(self.guest.pk, _room(Room.MEETING_ATTENDANTS, self.closed))
        )

    def test_open_meeting_is_allowed_as_member(self):
        self.assertTrue(may_join(self.member.pk, _room(Room.MEETING_VOTES, self.open)))
        self.assertTrue(
            may_join(self.member.pk, _room(Room.MEETING_SPEAKER, self.open))
        )
        self.assertFalse(
            may_join(self.member.pk, _room(Room.MEETING_ATTENDANTS, self.open))
        )

    def test_open_meeting_is_denied_as_non_member(self):
        self.assertFalse(
            may_join(self.non_member.pk, _room(Room.MEETING_VOTES, self.open))
        )
        self.assertFalse(
            may_join(self.non_member.pk, _room(Room.MEETING_SPEAKER, self.open))
        )

    def test_archived_meeting_is_denied_to_attendant(self):
        self.assertFalse(
            may_join(self.guest.pk, _room(Room.MEETING_VOTES, self.archived))
        )

    def test_every_meeting_room_is_allowed_as_admin(self):
        for meeting in (self.closed, self.open, self.archived):
            for kind in MEETING_ROOMS:
                room = _room(kind, meeting)
                self.assertTrue(may_join(self.admin.pk, room), room)

    def test_meeting_admin_permissions_are_enough(self):
        user = UserFactory.create()
        user.user_permissions.add(
            _permission("voting.view_meeting"),
            _permission("voting.view_attendant"),
        )
        self.assertTrue(may_join(user.pk, _room(Room.MEETING_SPEAKER, self.closed)))
        self.assertTrue(may_join(user.pk, _room(Room.MEETING_ATTENDANTS, self.closed)))

    def test_vote_counter_sees_speakers_but_not_votes(self):
        # voting_counter in the profile privileges is only voting.view_meeting.
        user = UserFactory.create()
        user.user_permissions.add(_permission("voting.view_meeting"))
        self.assertTrue(may_join(user.pk, _room(Room.MEETING_SPEAKER, self.closed)))
        self.assertFalse(may_join(user.pk, _room(Room.MEETING_VOTES, self.closed)))

    def test_vote_admin_sees_votes_but_not_speakers(self):
        # VoteAdminViewSet reads need voting.view_vote.
        user = UserFactory.create()
        user.user_permissions.add(_permission("voting.view_vote"))
        self.assertTrue(may_join(user.pk, _room(Room.MEETING_VOTES, self.closed)))
        self.assertFalse(may_join(user.pk, _room(Room.MEETING_SPEAKER, self.closed)))

    def test_missing_meeting_is_denied_as_admin(self):
        self.assertFalse(may_join(self.admin.pk, room_name(Room.MEETING_VOTES, 999999)))

    def test_inactive_user_is_denied(self):
        self.guest.is_active = False
        self.guest.save()
        self.assertFalse(
            may_join(self.guest.pk, _room(Room.MEETING_VOTES, self.closed))
        )

    def test_unknown_rooms_are_denied_as_admin(self):
        prefix = Room.MEETING_VOTES
        valid = _room(prefix, self.open)
        for room in (
            "",
            "lobby",
            f"{prefix}_",
            f"{prefix}_abc",
            f"{prefix}_0{self.open.pk}",
            f"{valid} ",
            f"{valid}\n",
            f"{prefix.capitalize()}_{self.open.pk}",
            f"meeting_ballots_{self.open.pk}",
            "aBcD1234efgh5678AAAA",  # another client's sid room
        ):
            self.assertFalse(may_join(self.admin.pk, room), repr(room))


class MayJoinDoorkeeperRoomTests(AuthenticatedTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.meeting = MeetingFactory.create()
        cls.occurrence = Occurrence.objects.create(
            name="Pub", clear_data=cls.meeting.clear_data
        )

    def test_doorkeepers_are_denied_as_member(self):
        self.assertFalse(
            may_join(self.member.pk, _room(Room.EVENT_DOORKEEPERS, self.meeting))
        )

    def test_doorkeepers_are_allowed_as_admin(self):
        for event in (self.meeting, self.occurrence):
            room = _room(Room.EVENT_DOORKEEPERS, event)
            self.assertTrue(may_join(self.admin.pk, room), room)

    def test_doorkeepers_need_the_event_type_permission(self):
        user = UserFactory.create()
        user.user_permissions.add(
            _permission("checkin.view_doorkeeper"),
            _permission("attendance.view_occurrence"),
        )
        self.assertTrue(
            may_join(user.pk, _room(Room.EVENT_DOORKEEPERS, self.occurrence))
        )
        self.assertFalse(may_join(user.pk, _room(Room.EVENT_DOORKEEPERS, self.meeting)))

    def test_missing_event_is_denied_as_admin(self):
        self.assertFalse(
            may_join(self.admin.pk, room_name(Room.EVENT_DOORKEEPERS, 999999))
        )


@patch("backend.app.sockets.sio.enter_room", new_callable=AsyncMock)
@patch(
    "backend.app.sockets.sio.get_session",
    new_callable=AsyncMock,
    return_value={"user_id": 1},
)
@patch("backend.app.sockets.sio.rooms", return_value=["sid"])
class JoinHandlerTests(SimpleTestCase):
    async def test_malformed_payloads_are_rejected(self, rooms, session, enter):
        for data in (None, VOTES_ROOM, [], {}, {"room": 1}, {"room": "m" * 65}):
            with patch("backend.app.sockets._authorize_join") as authorize:
                ack = await join("sid", data)
            self.assertEqual(ack, {"ok": False, "error": "invalid_room"}, data)
            authorize.assert_not_called()
        enter.assert_not_called()

    async def test_forbidden_room_is_not_entered(self, rooms, session, enter):
        with patch(
            "backend.app.sockets._authorize_join", return_value=False
        ) as authorize:
            ack = await join("sid", {"room": VOTES_ROOM})
        self.assertEqual(ack, {"ok": False, "error": "forbidden"})
        authorize.assert_called_once_with(1, VOTES_ROOM)
        enter.assert_not_called()

    async def test_allowed_room_is_entered(self, rooms, session, enter):
        with patch("backend.app.sockets._authorize_join", return_value=True):
            ack = await join("sid", {"room": VOTES_ROOM})
        self.assertEqual(ack, {"ok": True})
        enter.assert_awaited_once_with("sid", VOTES_ROOM)

    async def test_session_without_user_is_forbidden(self, rooms, session, enter):
        session.return_value = {}
        with patch("backend.app.sockets._authorize_join") as authorize:
            ack = await join("sid", {"room": VOTES_ROOM})
        self.assertEqual(ack, {"ok": False, "error": "forbidden"})
        authorize.assert_not_called()
        enter.assert_not_called()

    async def test_room_count_is_capped(self, rooms, session, enter):
        rooms.return_value = ["sid"] + [
            room_name(Room.MEETING_VOTES, i)
            for i in range(1, MAX_ROOMS_PER_CONNECTION + 1)
        ]
        with patch("backend.app.sockets._authorize_join") as authorize:
            ack = await join("sid", {"room": SPEAKER_ROOM})
        self.assertEqual(ack, {"ok": False, "error": "too_many_rooms"})
        authorize.assert_not_called()
        enter.assert_not_called()

    async def test_rejoining_a_room_needs_no_new_check(self, rooms, session, enter):
        rooms.return_value = ["sid", VOTES_ROOM]
        with patch("backend.app.sockets._authorize_join") as authorize:
            ack = await join("sid", {"room": VOTES_ROOM})
        self.assertEqual(ack, {"ok": True})
        authorize.assert_not_called()

    async def test_room_cap_holds_for_concurrent_joins(self, rooms, session, enter):
        entered = set()
        rooms.side_effect = lambda sid: [sid, *entered]
        enter.side_effect = lambda sid, room: entered.add(room)

        def slow_authorize(user_id, room):
            time.sleep(0.005)  # let the other join tasks run meanwhile
            return True

        count = MAX_ROOMS_PER_CONNECTION + 8
        with patch("backend.app.sockets._authorize_join", slow_authorize):
            acks = await asyncio.gather(
                *(
                    join("sid", {"room": room_name(Room.MEETING_VOTES, i)})
                    for i in range(1, count + 1)
                )
            )
        self.assertEqual(len(entered), MAX_ROOMS_PER_CONNECTION)
        self.assertEqual(
            sum(ack == {"ok": False, "error": "too_many_rooms"} for ack in acks), 8
        )


@patch("backend.app.sockets.sio.leave_room", new_callable=AsyncMock)
class LeaveHandlerTests(SimpleTestCase):
    async def test_own_sid_room_cannot_be_left(self, leave_room):
        ack = await leave("sid", {"room": "sid"})
        self.assertEqual(ack, {"ok": False, "error": "invalid_room"})
        leave_room.assert_not_called()

    async def test_malformed_payload_is_rejected(self, leave_room):
        ack = await leave("sid", None)
        self.assertEqual(ack, {"ok": False, "error": "invalid_room"})
        leave_room.assert_not_called()

    async def test_room_is_left(self, leave_room):
        ack = await leave("sid", {"room": VOTES_ROOM})
        self.assertEqual(ack, {"ok": True})
        leave_room.assert_awaited_once_with("sid", VOTES_ROOM)
