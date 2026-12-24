# Register your models here.
from django.contrib import admin

from friends.models import FriendRequest, Friendship


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ["id", "user_1", "user_2", "created_at"]


@admin.register(FriendRequest)
class UserRatingAdmin(admin.ModelAdmin):
    list_display = ["id", "sent_by", "sent_to", "status", "created_at"]
