# Create your views here.
from rest_framework import mixins, status, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from friends.models import FriendRequest
from friends.serializers import FriendRequestCreateSerializer, FriendRequestListSerializer
from friends.services import auto_accept_mutual_request


class FriendRequestPagination(PageNumberPagination):
    page_size = 10


class FriendRequestViewSet(
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    pagination_class = FriendRequestPagination

    def get_queryset(self):
        return (
            FriendRequest.objects.filter(
                sent_to=self.request.user,
                status=FriendRequest.Status.WAITING,
            )
            .select_related("sent_by")
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        if self.action == "list":
            return FriendRequestListSerializer
        return FriendRequestCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        serializer.save(sent_by=request.user)

        sent_to = serializer.validated_data["sent_to"]
        sent_by = request.user
        friends = auto_accept_mutual_request(sent_by, sent_to)

        if friends:
            return Response(
                {
                    "message": f"Player {sent_to.username} has already sent request friend to you so now you become friends"
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(
            {"message": f"Friend Request sent to {sent_to.username} successfully"}, status=status.HTTP_201_CREATED
        )
