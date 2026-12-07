import json
from django.db import IntegrityError, transaction
from .factories import UserFactory
from .utils import AuthenticatedTestCase
from ..models import Profile


class ProfileTest(AuthenticatedTestCase):
    """Tests for endpoints under /account/profile."""

    @classmethod
    def setUpTestData(cls):
        cls.other_member = UserFactory.create()

    def test_get_own_profile(self):
        """Test that a user can get their own profile."""
        response = self.member_client.get("/account/profile/me/")

        self.assertEqual(response.status_code, 200)
        response_data = json.loads(response.content.decode("utf-8"))
        self.assertEqual(
            int(response_data["liu_card_id"]), self.member.profile.liu_card_id
        )

    def test_patch_own_profile(self):
        """Test that a user can PATCH update their own profile."""
        new_card_id = "12345678901234567"

        response = self.member_client.patch(
            "/account/profile/me/",
            data={"liu_card_id": new_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        response_data = json.loads(response.content.decode("utf-8"))
        self.assertEqual(response_data.get("liu_card_id"), new_card_id)
        profile = Profile.objects.get(user=self.member)
        self.assertEqual(profile.liu_card_id, new_card_id)

    def test_patch_own_profile_to_another_users_card_id(self):
        """Test that a user cannot use a card id that belongs to another profile."""
        other_card_id = Profile.objects.get(user=self.other_member).liu_card_id

        response = self.member_client.patch(
            "/account/profile/me/",
            data={"liu_card_id": other_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("liu_card_id", response.data)
        self.assertNotEqual(
            Profile.objects.get(user=self.member).liu_card_id, other_card_id
        )

    def test_clear_own_card_id(self):
        """Test that a user can clear their own card id."""
        response = self.member_client.patch(
            "/account/profile/me/",
            data={"liu_card_id": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Profile.objects.get(user=self.member).liu_card_id)

    def test_empty_card_id_is_stored_as_null(self):
        """Test that an empty card id is stored as NULL, since NULL is not unique."""
        response = self.member_client.patch(
            "/account/profile/me/",
            data={"liu_card_id": ""},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Profile.objects.get(user=self.member).liu_card_id)

    def test_put_own_profile(self):
        """Test that a user can PUT update their own profile."""

        response = self.member_client.put(
            "/account/profile/me/",
            data={"liu_card_id": self.member.profile.liu_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        response_data = json.loads(response.content.decode("utf-8"))
        self.assertEqual(
            int(response_data.get("liu_card_id")), self.member.profile.liu_card_id
        )

    def test_put_own_profile_to_another_users_card_id(self):
        """Test that a user cannot PUT another user's card id on their profile."""
        response = self.member_client.put(
            "/account/profile/me/",
            data={"liu_card_id": self.other_member.profile.liu_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("liu_card_id", response.data)

    def test_delete_own_profile(self):
        """Test that a user cannot delete their own profile."""
        response = self.member_client.delete("/account/profile/me/")
        self.assertEqual(response.status_code, 405)

        db_profile = Profile.objects.filter(id=self.member.id).first()
        self.assertIsNotNone(db_profile)

    def test_get_other_profile(self):
        """Test that a user can get another user's profile."""
        response = self.member_client.get(f"/account/profile/{self.other_member.id}/")
        self.assertEqual(response.status_code, 200)
        response_data = json.loads(response.content.decode("utf-8"))
        self.assertEqual(response_data["first_name"], self.other_member.first_name)
        self.assertNotIn("liu_card_id", response_data)

    def test_patch_other_profile(self):
        """Test that a user cannot update another user's profile."""
        response = self.member_client.patch(
            f"/account/profile/{self.other_member.id}/",
            data={"liu_card_id": self.member.profile.liu_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 405)

        db_profile = Profile.objects.filter(id=self.other_member.id).first()
        self.assertNotEqual(db_profile.liu_card_id, self.member.profile.liu_card_id)

    def test_put_other_profile(self):
        """Test that a user cannot update another user's profile."""
        response = self.member_client.put(
            f"/account/profile/{self.other_member.id}/",
            data={"liu_card_id": self.member.profile.liu_card_id},
            format="json",
        )
        self.assertEqual(response.status_code, 405)

        db_profile = Profile.objects.filter(id=self.other_member.id).first()
        self.assertNotEqual(db_profile.liu_card_id, self.member.profile.liu_card_id)

    def test_delete_other_profile(self):
        """Test that a user cannot delete another user's profile."""
        response = self.member_client.delete(
            f"/account/profile/{self.other_member.id}/"
        )
        self.assertEqual(response.status_code, 405)

        db_profile = Profile.objects.filter(id=self.other_member.id).first()
        self.assertIsNotNone(db_profile)

    def test_create_profile(self):
        """Test that a user cannot create a new profile."""
        response = self.member_client.post(
            "/account/profile/", data={"liu_card_id": 123456}, format="json"
        )
        self.assertEqual(response.status_code, 405)
        db_profile = Profile.objects.filter(liu_card_id=123456).first()
        self.assertIsNone(db_profile)

    def test_liu_card_id_is_unique_in_database(self):
        """Test that the database rejects duplicate card ids."""
        other_card_id = Profile.objects.get(user=self.other_member).liu_card_id

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Profile.objects.filter(user=self.member).update(
                    liu_card_id=other_card_id
                )

    def test_list_all_profiles(self):
        """Test that a user can get all profiles."""
        response = self.member_client.get("/account/profile/")

        self.assertEqual(response.status_code, 200)
        response_data = json.loads(response.content.decode("utf-8"))

        len_profiles_from_db = Profile.objects.all().count()

        self.assertEqual(len(response_data), len_profiles_from_db)
