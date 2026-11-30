from django.db.models import ObjectDoesNotExist
from rest_framework.permissions import BasePermission
from django.contrib.contenttypes.models import ContentType
from .models import EventBase, Doorkeeper


class OnlyDoorkeepersRegister(BasePermission):
    def has_permission(self, request, view):
        # Non POST actions are not allowed but should not return a 403.
        # This makes sure they can return the 405
        if request.method != "POST":
            return True

        if request.user:
            try:
                event = EventBase.objects.get(pk=request.data["event"])
            except ObjectDoesNotExist:
                return False
            return Doorkeeper.objects.filter(user=request.user, event=event).exists()
        else:
            return False


class DoorkeeperPermission(BasePermission):
    """
    Object-level permission to only allow owners of an object to edit it.
    Assumes the model instance has an `owner` attribute.
    """

    def event_permission(self, event_meta, t):
        return event_meta.app_label + "." + t + "_" + event_meta.model

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False

        if request.method == "GET":
            # DoorkeeperViewSet.get_queryset filters on the query parameter,
            # so check that one and never an event_id in a GET body.
            event_id = request.query_params.get("event_id")
        else:
            event_id = request.data.get("event_id")
            if event_id is None:
                event_id = request.query_params.get("event_id")

        if event_id is None:
            if getattr(view, "action", None) == "list":
                # Without an event the list would span every event type, and
                # event-type permissions could not be checked. medlem always
                # sends event_id; a single doorkeeper is checked per object.
                return False
            return (
                request.user.has_perm("checkin.view_doorkeeper")
                if request.method == "GET"
                else True
            )

        try:
            event = EventBase.objects.get_subclass(pk=event_id)
        except EventBase.DoesNotExist, ValueError, TypeError:
            return False

        # Create permission string for subclass of event
        # It will check if a user has permission to manipulate the EventBase type instead of a Doorkeeper.
        # Which is not entirely correct but should be fine.
        event_meta = ContentType.objects.get_for_model(event)

        if request.method == "GET":
            return request.user.has_perms(
                ["checkin.view_doorkeeper", self.event_permission(event_meta, "view")]
            )
        if request.method == "POST":
            return request.user.has_perms(
                ["checkin.add_doorkeeper", self.event_permission(event_meta, "add")]
            )

        return True

    def has_object_permission(self, request, view, obj):
        event = EventBase.objects.get_subclass(pk=obj.event.id)

        # Create permission string for subclass of event
        # It will check if a user has permission to manipulate the EventBase type instead of a Doorkeeper.
        # Which is not entirely correct but should be fine.
        event_meta = ContentType.objects.get_for_model(event)

        if request.method == "GET":
            return request.user.has_perms(
                ["checkin.view_doorkeeper", self.event_permission(event_meta, "view")]
            )
        if request.method == "DELETE":
            return request.user.has_perms(
                [
                    "checkin.delete_doorkeeper",
                    self.event_permission(event_meta, "delete"),
                ]
            )

        return True
