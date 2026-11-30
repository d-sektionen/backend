from ..membership.utils import check_membership
from .models import Attendant, Meeting

# The voting admin page lists meetings through MeetingAdminViewSet.
MEETING_ADMIN_PERMISSION = "voting.view_meeting"


def can_follow_meeting(user, meeting_id):
    """Whether user may see a meeting's votes and speaker queue.

    Meeting admins see every meeting. Others see a non-archived meeting they
    attend, or one with open attendance if they are members, because those
    members may attend it themselves at any time.
    """
    if user.has_perm(MEETING_ADMIN_PERMISSION):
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
