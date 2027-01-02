# Create your views here.
from django.db.models import Case, IntegerField, Q, Value, When
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.redis_client import r
from friends.exceptions import InvalidFriendRequestStatus
from friends.models import FriendRequest, Friendship
from friends.serializers import FriendRequestCreateSerializer, FriendRequestListSerializer, FriendshipSerializer
from friends.services import accept_friend_request, auto_accept_mutual_request, reject_friend_request


class FriendRequestPagination(PageNumberPagination):
    page_size = 10


class FriendshipPagination(PageNumberPagination):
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

    @extend_schema(
        summary="Create FriendRequest",
        description="""
        Creates FriendRequest object to provided in body user.
        
        Additionally: When provided user has already sent friend request to request user it means
        that both of them want to become friends so endpoint immediately creates Friendship model for them instead of 
        creating another FriendRequest.

        Business rules:
        - Authentication required.
        - Field "sent_to" is required and user with this id must exist.
        - Request user can't provided themselves in body as sent_to.
        - Request user can't create FriendRequest more than one to the same user in body.
        - Request user and provided user can't already be friends.
        """,
        responses={
            201: OpenApiResponse(description="FriendRequest or Friendship models created successfully"),
            401: OpenApiResponse(description="Unauthorized"),
            400: OpenApiResponse(description="Validation error"),
        },
    )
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

    @extend_schema(
        summary="Accept a friend request",
        description="""
          Accepts the provided friend request and changed its status as ACCEPTED

          Business rules:
          - Authentication is required, otherwise 401 is returned.
          - The friend request must exist, otherwise 404 is returned.
          - The friend request must be addressed to the requesting user, otherwise 404 is returned.
          - The friend request must have status WAITING, otherwise 404 is returned (400 if the status changes while the request is being processed).
          """,
        responses={
            200: OpenApiResponse(description="Friend request accepted successfully"),
            400: OpenApiResponse(description="Friend request is no longer waiting (status changed during the request)"),
            401: OpenApiResponse(description="Unauthorized"),
            404: OpenApiResponse(description="Friend request not found"),
        },
    )
    @action(detail=True, methods=["patch"])
    def accept_friend_request(self, request, pk=None):
        friend_request = self.get_object()
        try:
            accept_friend_request(friend_request.id)
            return Response(
                {
                    "message": "Friend Request accepted successfully",
                },
                status=status.HTTP_200_OK,
            )
        except InvalidFriendRequestStatus:
            return Response(
                {
                    "error": "Provided Friend Request has't status WAITING",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    @extend_schema(
        summary="Reject a friend request",
        description="""
              Rejects the provided friend request and changed its status as REJECTED

              Business rules:
              - Authentication is required, otherwise 401 is returned.
              - The friend request must exist, otherwise 404 is returned.
              - The friend request must be addressed to the requesting user, otherwise 404 is returned.
              - The friend request must have status WAITING, otherwise 404 is returned (400 if the status changes while the request is being processed).
              """,
        responses={
            200: OpenApiResponse(description="Friend request rejected successfully"),
            400: OpenApiResponse(description="Friend request is no longer waiting (status changed during the request)"),
            401: OpenApiResponse(description="Unauthorized"),
            404: OpenApiResponse(description="Friend request not found"),
        },
    )
    @action(detail=True, methods=["patch"])
    def reject_friend_request(self, request, pk=None):
        friend_request = self.get_object()
        try:
            reject_friend_request(friend_request.id)
            return Response(
                {
                    "message": "Friend Request rejected successfully",
                },
                status=status.HTTP_200_OK,
            )
        except InvalidFriendRequestStatus:
            return Response(
                {
                    "error": "Provided Friend Request has't status WAITING",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class FriendshipViewSet(
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    pagination_class = FriendshipPagination
    serializer_class = FriendshipSerializer

    def get_queryset(self):
        queryset = Friendship.objects.filter(Q(user_1=self.request.user) | Q(user_2=self.request.user)).select_related(
            "user_1", "user_2"
        )

        # Taking all user's friends ids
        friends_ids = [
            user_1 if self.request.user == user_2 else user_2
            for user_1, user_2 in queryset.values_list("user_1_id", "user_2_id")
        ]
        print(friends_ids)

        # Creating list where online friend = 1 and offline = 0
        pipe = r.pipeline()
        for friend_id in friends_ids:
            pipe.exists(f"user_{friend_id}_online")
        results = pipe.execute()
        print(results)

        # All user's friends who are online
        online_ids = [friend_id for friend_id, online in zip(friends_ids, results) if online == 1]

        # Endpoint returns user's friends who are online at first above of friends who are offline
        return queryset.annotate(
            friend_online=Case(
                When(Q(user_1_id__in=online_ids) | Q(user_2_id__in=online_ids), then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by("-friend_online", "-created_at", "-id")
