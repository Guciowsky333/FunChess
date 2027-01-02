import pytest
from rest_framework import status
from rest_framework.test import APIClient

from config.redis_client import r
from friends.models import FriendRequest, Friendship

# Tests for /api/friends/friend-requests/ endpoint


@pytest.mark.django_db
class TestFriendRequestViewSet:
    url = "/api/friends/friend-requests/"
    client = APIClient()

    # List method
    def test_list_authenticated(
        self, test_user_1, test_friend_request_test_user_1_older, test_friend_request_test_user_1_newer
    ):
        """
        In this test test_user_1 has 2 friend requests with status waiting. Expected that endpoint will return both of it
        started from the newer one 'test_friend_request_test_user_1_newer'
        """
        self.client.force_authenticate(test_user_1)

        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["results"]) == 2

        # First should be 'test_friend_request_test_user_1_newer' because it is newer
        assert response.data["results"][0]["id"] == test_friend_request_test_user_1_newer.id
        assert response.data["results"][0]["sent_by"] == test_friend_request_test_user_1_newer.sent_by.id
        assert response.data["results"][0]["sent_by_username"] == test_friend_request_test_user_1_newer.sent_by.username
        assert response.data["results"][0]["sent_to"] == test_user_1.id

        # Second should be 'test_friend_request_test_user_1_older'
        assert response.data["results"][1]["id"] == test_friend_request_test_user_1_older.id
        assert response.data["results"][1]["sent_by"] == test_friend_request_test_user_1_older.sent_by.id
        assert response.data["results"][1]["sent_by_username"] == test_friend_request_test_user_1_older.sent_by.username
        assert response.data["results"][1]["sent_to"] == test_user_1.id

    def test_list_unauthenticated(self):
        self.client.force_authenticate(None)
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    # Post method
    @pytest.mark.parametrize(
        "body, expected_message",
        [
            pytest.param({"sent_to": 999}, 'Invalid pk "999" - object does not exist.', id="User not exists"),
            pytest.param(
                {"sent_to": "str"},
                "Incorrect type. Expected pk value, received str.",
                id="Invalid type field 'sent_to'",
            ),
            pytest.param({"sent_to": ""}, "This field may not be null.", id="Field 'sent_to' is empty"),
            pytest.param({}, "This field is required.", id="Body is empty"),
        ],
    )
    def test_post_return_400_invalid_body(self, body, expected_message, test_user_1):
        self.client.force_authenticate(test_user_1)
        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["sent_to"][0] == expected_message

    def test_post_return_400_sending_request_to_yourself(self, test_user_1):
        """
        In this test test_user_1 tries to send friend request to themselves which should result as error
        """
        self.client.force_authenticate(test_user_1)
        body = {
            "sent_to": test_user_1.id,
        }
        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["non_field_errors"][0] == "You can't send FriendRequest to yourself"

    def test_post_return_400_request_already_sent(self, test_user_1, test_user_sent_to):
        """
        In this test test_user_1 has already sent FriendRequest to test_user_sent_to so he can't send another FriendRequest
        """
        # Creates manually FriendRequest from test_user_1 to test_user_sent_to
        FriendRequest.objects.create(sent_to=test_user_sent_to, sent_by=test_user_1)

        self.client.force_authenticate(test_user_1)
        body = {
            "sent_to": test_user_sent_to.id,
        }
        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["non_field_errors"][0] == "You already sent FriendRequest to provided player"

    @pytest.mark.parametrize(
        "user",
        [
            pytest.param("test_user_1", id="test_user_1"),
            pytest.param("test_user_sent_to", id="test_user_sent_to"),
        ],
    )
    def test_post_return_400_players_are_already_friends(self, test_user_1, test_user_sent_to, user):
        """
        In this test both players are already friends so any of them can't send another FriendRequest
        to their friend.
        """

        # Creates Friendship between both users
        Friendship.objects.create(
            user_1=test_user_1,
            user_2=test_user_sent_to,
        )

        if user == "test_user_1":
            user = test_user_1
            body = {
                "sent_to": test_user_sent_to.id,
            }
        else:
            user = test_user_sent_to
            body = {
                "sent_to": test_user_1.id,
            }
        self.client.force_authenticate(user)

        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["non_field_errors"][0] == "You are already friends with provided player"

    # Happy path post
    def test_post_create_friend_request(self, test_user_1, test_user_sent_to):
        """
        In this test test_user_1 sent friend request to test_user_sent_to.Expected that our endpoint will
        return 201 and create a new FriendRequest.
        """
        self.client.force_authenticate(test_user_1)
        body = {
            "sent_to": test_user_sent_to.id,
        }
        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_201_CREATED
        assert FriendRequest.objects.filter(
            sent_by=test_user_1, sent_to=test_user_sent_to, status=FriendRequest.Status.WAITING
        ).exists()

        assert response.data["message"] == f"Friend Request sent to {test_user_sent_to.username} successfully"

    def test_post_players_become_friends_immediately(self, test_user_1, test_user_sent_to):
        """
        In this test test_user_1 wanted to send friend request to 'test_user_sent_to' but it turns out that
        test_user_sent_to has already sent friend request to him so in this case endpoint should create Friendship for both players
        instead og creating FriendRequest because both players want to have themselves as friends.
        """
        # Creates FriendRequest from 'test_user_sent_to' to 'test_user_1'
        FriendRequest.objects.create(
            sent_by=test_user_sent_to,
            sent_to=test_user_1,
        )
        self.client.force_authenticate(test_user_1)
        body = {
            "sent_to": test_user_sent_to.id,
        }
        response = self.client.post(self.url, body)
        assert response.status_code == status.HTTP_201_CREATED
        assert Friendship.objects.filter(
            user_1=test_user_1,
            user_2=test_user_sent_to,
        ).exists()
        assert (
            response.data["message"]
            == f"Player {test_user_sent_to.username} has already sent request friend to you so now you become friends"
        )

    # Action patch accept_friend_request
    def test_patch_accept_return_404_not_exist_request(self, test_user_1):
        self.client.force_authenticate(test_user_1)
        response = self.client.patch(f"{self.url}not_exist_id/accept_friend_request/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.parametrize(
        "request_status",
        [
            pytest.param(FriendRequest.Status.ACCEPTED, id="Status ACCEPTED"),
            pytest.param(FriendRequest.Status.REJECTED, id="Status REJECTED"),
        ],
    )
    def test_patch_accept_return_404_different_status_than_waiting(self, test_friend_request, request_status):
        """
        Queryset in view take into accounts only friend request that have status WAITING so when user provided
        friend request with different status than WAITING endpoint should return 404.
        """

        # Change status of provided friend_request
        test_friend_request.status = request_status
        test_friend_request.save()

        self.client.force_authenticate(test_friend_request.sent_to)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/accept_friend_request/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_patch_accept_request_not_sent_to_user(self, test_user_1, test_friend_request):
        """
        In this test test_user_1 provided exsited id of friend request but this request is not his request
        so endpoint should return 404 and user shouldn't even know that not his request with correct id exists.
        """
        self.client.force_authenticate(test_user_1)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/accept_friend_request/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_patch_accept_request_accepted(self, test_friend_request):
        self.client.force_authenticate(test_friend_request.sent_to)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/accept_friend_request/")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["message"] == "Friend Request accepted successfully"

    def test_patch_accept_request_accepted_unauthenticated(self, test_friend_request):
        self.client.force_authenticate(None)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/accept_friend_request/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    # Action patch reject_friend_request
    def test_patch_reject_return_404_not_exist_request(self, test_user_1):
        self.client.force_authenticate(test_user_1)
        response = self.client.patch(f"{self.url}not_exist_id/reject_friend_request/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_patch_reject_request_not_sent_to_user(self, test_user_1, test_friend_request):
        """
        In this test test_user_1 provided exsited id of friend request but this request is not his request
        so endpoint should return 404 and user shouldn't even know that not his request with correct id exists.
        """
        self.client.force_authenticate(test_user_1)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/reject_friend_request/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_patch_reject_request_rejected(self, test_friend_request):
        self.client.force_authenticate(test_friend_request.sent_to)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/reject_friend_request/")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["message"] == "Friend Request rejected successfully"

    def test_patch_reject_request_unauthenticated(self, test_friend_request):
        self.client.force_authenticate(None)
        response = self.client.patch(f"{self.url}{test_friend_request.id}/reject_friend_request/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
class TestFriendshipViewSet:
    url = "/api/friends/"
    client = APIClient()

    # List method
    def test_list_friends(self, test_friendship_older, test_friendship_newer, test_user_1):
        """
        In this test test_user_1 is user_1 in 'test_friendship_newer' and in 'test_friendship_older'
        wants to check his list of friends. Expected that endpoint returns to him only information about
        fields user_2  in both friendship models because endpoint should return information about request user's
        friends in this case abut user_2 in both case.
        """

        self.client.force_authenticate(test_user_1)
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 2

        # First should be the older one so 'test_friendship_newer'
        assert response.data["results"][0]["id"] == test_friendship_newer.id
        assert response.data["results"][0]["friend"]["id"] == test_friendship_newer.user_2.id
        assert response.data["results"][0]["friend"]["username"] == test_friendship_newer.user_2.username

        # Second should be the older one
        assert response.data["results"][1]["id"] == test_friendship_older.id
        assert response.data["results"][1]["friend"]["id"] == test_friendship_older.user_2.id
        assert response.data["results"][1]["friend"]["username"] == test_friendship_older.user_2.username

    def test_list_friends_online_first(self, test_friendship_older, test_friendship_newer, test_user_1):
        """
        Our endpoint should always return user's friends who are online at first.In this case we manually
        create cache_key for user's friend in test_friendship_older (This simulates that this user in online right now)
        so test_friendship_older should be first even though it is older than test_friendship_newer.
        """

        self.client.force_authenticate(test_user_1)

        # Creates cache key for friend in test_friendship_older
        friend_cache = f"user_{test_friendship_older.user_2.id}_online"
        r.sadd(friend_cache, "test_channel_name")

        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_200_OK

        # Now test_friendship_older should be first because friend inside this friendship is online right now
        assert response.data["results"][0]["id"] == test_friendship_older.id
        assert r.exists(friend_cache)

        # And second should be test_friendship_newer because friend inside this friendship is offline
        assert response.data["results"][1]["id"] == test_friendship_newer.id

    def test_list_friends_unauthenticated(self):
        self.client.force_authenticate(None)
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    # Delete method
    @pytest.mark.parametrize(
        "users",
        [
            pytest.param("user_1", id="User_1"),
            pytest.param("user_2", id="User_2"),
        ],
    )
    def test_delete_friendship(self, test_friendship_older, users):
        """
        Only users inside the friendship model (user_1 or user_2) can delete their friendship model.
        """
        if users == "user_1":
            self.client.force_authenticate(test_friendship_older.user_1)
        elif users == "user_2":
            self.client.force_authenticate(test_friendship_older.user_2)
        response = self.client.delete(f"{self.url}{test_friendship_older.id}/")
        assert response.status_code == status.HTTP_204_NO_CONTENT

        assert not Friendship.objects.filter(id=test_friendship_older.id).exists()

    def test_delete_friendship_return_404_user_not_belongs(self, test_friendship_older, test_user_sent_by):
        """
        In this test we check if our endpoint correctly will return 404 for user who provided not him friendship id.
        test_user_sent_by not belongs to "test_friendship_older" so endpoint should return 404.
        """
        self.client.force_authenticate(test_user_sent_by)
        response = self.client.delete(f"{self.url}{test_friendship_older.id}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_delete_friendship_return_404_not_existing_friendship(self, test_user_1):
        self.client.force_authenticate(test_user_1)
        response = self.client.delete(f"{self.url}not_existing_id/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_delete_friendship_unauthenticated(self):
        self.client.force_authenticate(None)
        response = self.client.delete(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
