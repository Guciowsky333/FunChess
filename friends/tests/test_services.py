import pytest
from django.db.models import Q

from friends.exceptions import InvalidFriendRequestStatus
from friends.models import FriendRequest, Friendship
from friends.services import (
    _create_friendship_for_users,
    accept_friend_request,
    auto_accept_mutual_request,
    reject_friend_request,
)


# Tests for "_create_friendship_for_users" function
def test_create_friendship_for_users(test_user_with_lower_id, test_user_with_higher_id):
    """
    Expected that our function will create a friendship between two users, and it will sort
    ids of both players and established field user_1 as "test_user_with_lower_id"
    and field user_2 as "test_user_with_higher_id.
    """

    _create_friendship_for_users(test_user_with_higher_id, test_user_with_lower_id)
    assert Friendship.objects.filter(user_1=test_user_with_lower_id, user_2=test_user_with_higher_id).exists()


# Tests for "auto_accept_mutual_request" function
def test_auto_accept_mutual_request_not_mutual_request(test_user_sent_by, test_user_sent_to):
    """
    In this test 'test_user_sent_by' sent friend request to 'test_user_sent_to' and 'test_user_sent_to' didn't send friend request
    to 'test_user_sent_by' so expected that our function "auto_accept_mutual_request" just return False because both
    users didn't send to each other friend request.
    """
    friends = auto_accept_mutual_request(test_user_sent_by, test_user_sent_to)
    assert not friends


def test_auto_accept_mutual_request_mutual_request(test_user_sent_by, test_user_sent_to):
    """
    In this test 'test_user_sent_by' wants to send friend request to 'test_user_sent_to' but it turns out
    that 'test_user_sent_to' has already sent friend request to 'test_user_sent_by'.So expected that function will
    create Friendship object between both of them and return True.
    """

    # Creates FriendRequest object where as sent_by sets 'test_user_sent_to' and as sent_to sets 'test_user_sent_by'
    FriendRequest.objects.create(
        sent_by=test_user_sent_to,
        sent_to=test_user_sent_by,
        status=FriendRequest.Status.WAITING,
    )
    friends = auto_accept_mutual_request(test_user_sent_by, test_user_sent_to)
    assert friends

    # Checks if function correctly created Friendship model between both users
    assert Friendship.objects.filter(
        Q(user_1=test_user_sent_by, user_2=test_user_sent_to) | Q(user_1=test_user_sent_to, user_2=test_user_sent_by)
    ).exists()


# Tests for 'accept_friend_request'
def test_accept_friend_request(test_friend_request):
    accept_friend_request(test_friend_request.id)
    test_friend_request.refresh_from_db()

    sent_to = test_friend_request.sent_to
    sent_by = test_friend_request.sent_by

    assert test_friend_request.status == FriendRequest.Status.ACCEPTED
    assert Friendship.objects.filter(Q(user_1=sent_by, user_2=sent_to) | Q(user_1=sent_to, user_2=sent_by)).exists()


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(FriendRequest.Status.ACCEPTED, id="Status ACCEPTED"),
        pytest.param(FriendRequest.Status.REJECTED, id="Status REJECTED"),
    ],
)
def test_accept_friend_request_wrong_status(test_friend_request, status):
    test_friend_request.status = status
    test_friend_request.save()

    with pytest.raises(InvalidFriendRequestStatus):
        accept_friend_request(test_friend_request.id)


# Tests for 'reject_friend_request' function
def test_reject_friend_request(test_friend_request):
    reject_friend_request(test_friend_request.id)
    test_friend_request.refresh_from_db()

    assert test_friend_request.status == FriendRequest.Status.REJECTED


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(FriendRequest.Status.ACCEPTED, id="Status ACCEPTED"),
        pytest.param(FriendRequest.Status.REJECTED, id="Status REJECTED"),
    ],
)
def test_reject_friend_request_wrong_status(test_friend_request, status):
    test_friend_request.status = status
    test_friend_request.save()

    with pytest.raises(InvalidFriendRequestStatus):
        reject_friend_request(test_friend_request.id)
