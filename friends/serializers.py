from django.db.models import Q
from rest_framework import serializers

from friends.models import FriendRequest, Friendship


class FriendRequestListSerializer(serializers.ModelSerializer):
    sent_by_username = serializers.CharField(source="sent_by.username", read_only=True)

    class Meta:
        model = FriendRequest
        fields = ["id", "sent_by", "sent_by_username", "sent_to", "status"]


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
