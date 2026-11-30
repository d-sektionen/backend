from ..membership.utils import check_membership
from .models import Attendant, Meeting

# Admin permissions per kind of meeting data, as the admin API checks them:
# votes through VoteAdminViewSet; the speaker queue on the voting admin and
# counter pages, which only need to list meetings (MeetingAdminViewSet).
VOTES_ADMIN_PERMISSION = "voting.view_vote"
SPEAKERS_ADMIN_PERMISSION = "voting.view_meeting"


def can_follow_meeting(user, meeting_id, admin_permission):
    """Whether user may see a meeting's live data.

    Users with admin_permission see every meeting. Others see a non-archived
    meeting they attend, or one with open attendance if they are members,
    because those members may attend it themselves at any time.
    """
    if user.has_perm(admin_permission):
        return Meeting.objects.filter(pk=meeting_id).exists()
    open_attendance = (
        Meeting.objects.filter(pk=meeting_id, archived=False)
        .values_list("open_attendance", flat=True)
        .first()
    )
    if open_attendance is None:
        return False
    if Attendant.objects.filter(meeting_id=meeting_id, user=user).exists():
        return True
    return open_attendance and check_membership(user.get_username())


def can_follow_votes(user, meeting_id):
    return can_follow_meeting(user, meeting_id, VOTES_ADMIN_PERMISSION)


def can_follow_speakers(user, meeting_id):
    return can_follow_meeting(user, meeting_id, SPEAKERS_ADMIN_PERMISSION)
