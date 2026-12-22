from django.db import transaction

from accounts.models import CustomUser
from friends.exceptions import InvalidFriendRequestStatus
from friends.models import FriendRequest, Friendship


def _create_friendship_for_users(user1: CustomUser, user2: CustomUser) -> None:
    """
    Creates a friendship between user1 and user2

    Important: Function sorted ids of both players and established field user_1 inside Friendship object
    as user with lower id and field user_2 as user with higher id to prevent creating Friendship twice between
    the same users in reverse order.
    """
    user_1_id, user_2_id = sorted([user1.id, user2.id])
    Friendship.objects.create(
        user_1_id=user_1_id,
        user_2_id=user_2_id,
    )


def auto_accept_mutual_request(sent_by: CustomUser, sent_to: CustomUser) -> bool:
    """
    Returns True if the user to which sent_by user wants to send a friend request already sent friend request.
    If both users want to send friend requests to each other instead of creating another FriendRequest object and waiting until one of them
    accepted it, function automatically create Friendship object for both players.
    """

    with transaction.atomic():
        friends = False

        # Takes FriendRequest sent by sent_to user if exist
        # Lock the fried request row to prevent accepting it twice concurrently
        # (here and in the accept-request endpoint)
        friend_request_from_sent_to = (
            FriendRequest.objects.select_for_update()
            .filter(
                sent_by=sent_to,
                sent_to=sent_by,
                status=FriendRequest.Status.WAITING,
            )
            .first()
        )
        if friend_request_from_sent_to:
            friend_request_from_sent_to.status = FriendRequest.Status.ACCEPTED
            friend_request_from_sent_to.save()

            # Creates Friendship for both players
            _create_friendship_for_users(sent_by, sent_to)

            friends = True
        return friends


def accept_friend_request(friend_request_id: int) -> None:
    """
    Takes provided friend_request by id (at this point we are sure that this friend_request exists, and it was
    sent to our user because our queryset in view already checked it) locks it and checks it's status (must be WAITING) to prevent
    accepting and rejecting friend request at the same time. Changed status as ACCEPTED and creates Friendship object for both players.
    """
    with transaction.atomic():
        # Lock friend_request
        friend_request = FriendRequest.objects.select_for_update().get(pk=friend_request_id)

        if friend_request.status != FriendRequest.Status.WAITING:
            raise InvalidFriendRequestStatus
        friend_request.status = FriendRequest.Status.ACCEPTED
        friend_request.save()

        _create_friendship_for_users(friend_request.sent_by, friend_request.sent_to)


def reject_friend_request(friend_request_id: int) -> None:
    """
    Takes friend_request by id in the same way as in "accept_friend_request" and changed it status as REJECTED
    """
    with transaction.atomic():
        # Lock friend_request
        friend_request = FriendRequest.objects.select_for_update().get(pk=friend_request_id)

        if friend_request.status != FriendRequest.Status.WAITING:
            raise InvalidFriendRequestStatus
        friend_request.status = FriendRequest.Status.REJECTED
        friend_request.save()
