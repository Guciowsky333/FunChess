from django.urls import include, path
from rest_framework.routers import DefaultRouter

from friends.views import FriendRequestViewSet, FriendshipViewSet

router = DefaultRouter()


router.register("friend-requests", FriendRequestViewSet, basename="friend-request")
router.register("", FriendshipViewSet, basename="friends")

urlpatterns = [
    path("", include(router.urls)),
]
