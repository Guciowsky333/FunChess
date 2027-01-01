from django.db.models import Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from accounts.models import CustomUser
from config.redis_client import r
from friends.models import FriendRequest, Friendship


class FriendRequestListSerializer(serializers.ModelSerializer):
    sent_by_username = serializers.CharField(source="sent_by.username", read_only=True)

    class Meta:
        model = FriendRequest
        fields = ["id", "sent_by", "sent_by_username", "sent_to", "status", "created_at"]


class FriendRequestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = FriendRequest
        fields = ["sent_to"]

    def validate(self, data):
        sent_by = self.context["request"].user
        sent_to = data["sent_to"]

        # User can't send FriendRequest to himself
        if sent_by == sent_to:
            raise serializers.ValidationError("You can't send FriendRequest to yourself")

        # Checks if self user already hasn't sent FriendRequest to provided user
        if FriendRequest.objects.filter(sent_to=sent_to, sent_by=sent_by, status=FriendRequest.Status.WAITING).exists():
            raise serializers.ValidationError("You already sent FriendRequest to provided player")

        # Checks whether the two users are already friends
        if Friendship.objects.filter(Q(user_1=sent_by, user_2=sent_to) | Q(user_1=sent_to, user_2=sent_by)).exists():
            raise serializers.ValidationError("You are already friends with provided player")
        return data


class FriendSerializer(serializers.ModelSerializer):
    is_online = serializers.SerializerMethodField()
    last_seen = serializers.SerializerMethodField()

    def get_is_online(self, obj):
        """
        Returns True if user has active cache key in format "user_{user.id}_online"
        """
        user_cache_key = f"user_{obj.id}_online"
        if r.exists(user_cache_key):
            return True
        return False

    def get_last_seen(self, obj):
        """
        If user is online there isn't needs to return his last seen time just return None.
        If user is not online return his last seen date.
        """

        is_online = self.get_is_online(obj)

        if not is_online:
            return obj.last_seen

        return None

    class Meta:
        model = CustomUser
        fields = ["id", "username", "avatar", "is_online", "last_seen"]


class FriendshipSerializer(serializers.ModelSerializer):
    friend = serializers.SerializerMethodField()

    @extend_schema_field(FriendSerializer)
    def get_friend(self, obj):
        """
        Return request user's friend id, username and avatar
        """
        request_user = self.context["request"].user
        if obj.user_1 == request_user:
            return FriendSerializer(obj.user_2).data
        return FriendSerializer(obj.user_1).data

    class Meta:
        model = Friendship
        fields = ["id", "friend", "created_at"]
