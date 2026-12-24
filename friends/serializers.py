from django.db.models import Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from accounts.models import CustomUser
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
    class Meta:
        model = CustomUser
        fields = ["id", "username", "avatar"]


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
