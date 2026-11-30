import json

from django.contrib.auth.models import Permission
from rest_framework.test import APIClient

from backend.account.tests.factories import UserFactory
from backend.account.tests.utils import AuthenticatedTestCase
from backend.attendance.models import Occurrence
from backend.checkin.models import Doorkeeper
from backend.voting.tests.factories import MeetingFactory

URL = "/checkin/doorkeepers/"


def _get_with_body(client, url, body):
    return client.generic(
        "GET", url, data=json.dumps(body), content_type="application/json"
    )


class DoorkeeperPermissionTests(AuthenticatedTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.meeting = MeetingFactory.create()
        cls.occurrence = Occurrence.objects.create(
            name="Pub", clear_data=cls.meeting.clear_data
        )
        Doorkeeper.objects.create(user=cls.member, event=cls.meeting)
        cls.pub_admin = UserFactory.create()
        cls.pub_admin.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="checkin", codename="view_doorkeeper"
            ),
            Permission.objects.get(
                content_type__app_label="attendance", codename="view_occurrence"
            ),
        )
        cls.pub_admin_client = APIClient()
        cls.pub_admin_client.force_authenticate(cls.pub_admin)

    def test_unknown_event_in_body_is_denied_when_logged_out(self):
        response = _get_with_body(APIClient(), URL, {"event_id": 999999})
        self.assertIn(response.status_code, (401, 403))

    def test_unknown_event_is_denied_as_member(self):
        response = self.member_client.get(URL, {"event_id": 999999})
        self.assertEqual(response.status_code, 403)
        response = _get_with_body(self.member_client, URL, {"event_id": 999999})
        self.assertEqual(response.status_code, 403)

    def test_body_event_cannot_stand_in_for_query_event(self):
        # Allowed for the occurrence in the body, asks for the meeting's list.
        response = _get_with_body(
            self.pub_admin_client,
            f"{URL}?event_id={self.meeting.pk}",
            {"event_id": self.occurrence.pk},
        )
        self.assertEqual(response.status_code, 403)

    def test_event_type_admin_sees_own_event_type(self):
        response = self.pub_admin_client.get(URL, {"event_id": self.occurrence.pk})
        self.assertEqual(response.status_code, 200)

    def test_invalid_event_id_is_denied_as_admin(self):
        response = self.admin_client.get(URL, {"event_id": "abc"})
        self.assertEqual(response.status_code, 403)

    def test_doorkeepers_are_listed_as_admin(self):
        response = self.admin_client.get(URL, {"event_id": self.meeting.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_list_without_event_is_denied(self):
        for client in (self.pub_admin_client, self.admin_client):
            self.assertEqual(client.get(URL).status_code, 403)

    def test_assigned_doorkeeper_cannot_list_doorkeepers(self):
        # Doorkeepers work through /checkin/events/; the list is for admins.
        response = self.member_client.get(URL, {"event_id": self.meeting.pk})
        self.assertEqual(response.status_code, 403)

    def test_single_doorkeeper_needs_the_event_type_permission(self):
        doorkeeper = Doorkeeper.objects.get(event=self.meeting)
        url = f"{URL}{doorkeeper.pk}/"
        self.assertEqual(self.pub_admin_client.get(url).status_code, 403)
        self.assertEqual(self.admin_client.get(url).status_code, 200)
