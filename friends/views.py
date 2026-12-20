# Create your views here.

from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from friends.models import FriendRequest
from friends.serializers import FriendRequestCreateSerializer, FriendRequestListSerializer


class FriendRequestViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return FriendRequest.objects.filter(
            sent_to=self.request.user,
            status=FriendRequest.Status.WAITING,
        ).select_related("sent_by")

    def get_serializer_class(self):
        if self.action == "list":
            return FriendRequestListSerializer
        return FriendRequestCreateSerializer
