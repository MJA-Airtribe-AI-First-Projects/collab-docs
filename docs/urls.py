from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import UserViewSet, WorkspaceViewSet


router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("workspaces", WorkspaceViewSet, basename="workspace")

urlpatterns = router.urls
urlpatterns += [
    path(
        "workspace/<uuid:pk>/",
        WorkspaceViewSet.as_view({"get": "retrieve"}),
        name="workspace-detail",
    )
]
