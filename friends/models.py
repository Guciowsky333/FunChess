from django.conf import settings
from django.db import models
from django.db.models import F, Q

# Create your models here.


class FriendRequest(models.Model):
    class Status(models.TextChoices):
        WAITING = "waiting"
        REJECTED = "rejected"
        ACCEPTED = "accepted"

    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_by")
    sent_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_to")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    created_at = models.DateTimeField(auto_now_add=True)


class Friendship(models.Model):
    user_1 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_1")
    user_2 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_2")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user_1", "user_2"], name="unique_friend"),
            models.CheckConstraint(condition=Q(user_1__lt=F("user_2")), name="friendship_id_user_1_lt_user_2"),
        ]
