from django.urls import include, path
from rest_framework.routers import DefaultRouter

from friends.views import FriendRequestViewSet

router = DefaultRouter()


router.register("friend-requests", FriendRequestViewSet, basename="friend-request")

urlpatterns = [
    path("", include(router.urls)),
]
