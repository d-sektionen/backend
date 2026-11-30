from django.contrib.auth.models import Permission
from rest_framework.test import APIClient

from ...account.tests.factories import UserFactory
from ...account.tests.utils import AuthenticatedTestCase
from ..models import SpeakerRequest
from .factories import (
    AttendantFactory,
    MeetingFactory,
)


class SpeakerTest(AuthenticatedTestCase):
    """Tests for endpoints under /voting/speakers."""

    @classmethod
    def setUpTestData(cls):
        cls.meeting = MeetingFactory.create(open_attendance=True)
        AttendantFactory.create(meeting=cls.meeting, user=cls.member)

    def test_request_to_speak_as_member(self):
        data = {"meeting_id": self.meeting.id, "prioritized": True}
        response = self.member_client.post(
            f"/voting/speakers/?meeting_id={self.meeting.id}", data=data, format="json"
        )

        self.assertEqual(response.status_code, 201)

    def test_remove_from_speak_as_member(self):
        data = {"meeting_id": self.meeting.id, "prioritized": True}
        response = self.member_client.post(
            f"/voting/speakers/?meeting_id={self.meeting.id}", data=data, format="json"
        )

        self.assertEqual(response.status_code, 201)

    def test_request_to_speak_as_non_attending_member(self):
        meeting = MeetingFactory.create()
        data = {"meeting_id": meeting.id, "prioritized": True}
        response = self.member_client.post(
            f"/voting/speakers/?meeting_id={self.meeting.id}", data=data, format="json"
        )

        self.assertEqual(response.status_code, 400)


class SpeakerListVisibilityTest(AuthenticatedTestCase):
    """GET /voting/speakers/ shows a queue only to those following the meeting."""

    @classmethod
    def setUpTestData(cls):
        cls.meeting = MeetingFactory.create(open_attendance=False)
        cls.guest = UserFactory.create()
        AttendantFactory.create(meeting=cls.meeting, user=cls.guest)
        SpeakerRequest.objects.create(meeting=cls.meeting, user=cls.guest)
        cls.url = f"/voting/speakers/?meeting_id={cls.meeting.id}"

    def test_list_is_empty_as_non_member(self):
        response = self.non_member_client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_list_is_empty_as_non_attending_member(self):
        response = self.member_client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_list_is_shown_to_attending_guest(self):
        client = APIClient()
        client.force_authenticate(self.guest)
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_list_is_shown_to_vote_counter(self):
        # The counter page lists speakers with only voting.view_meeting.
        counter = UserFactory.create()
        counter.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="voting", codename="view_meeting"
            )
        )
        client = APIClient()
        client.force_authenticate(counter)
        response = client.get(self.url)
        self.assertEqual(len(response.data), 1)

    def test_list_is_shown_as_admin(self):
        response = self.admin_client.get(self.url)
        self.assertEqual(len(response.data), 1)

    def test_list_without_meeting_is_empty_as_admin(self):
        for url in ("/voting/speakers/", "/voting/speakers/?meeting_id=abc"):
            response = self.admin_client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertEqual(response.data, [], url)
