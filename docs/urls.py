from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import (
    DocumentViewSet,
    LoginView,
    LogoutView,
    RefreshView,
    UserViewSet,
    WorkspaceViewSet,
)


router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("workspaces", WorkspaceViewSet, basename="workspace")
router.register("documents", DocumentViewSet, basename="document")

urlpatterns = router.urls
urlpatterns += [
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", RefreshView.as_view(), name="auth-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path(
        "workspace/<uuid:pk>/",
        WorkspaceViewSet.as_view({"get": "retrieve"}),
        name="workspace-detail",
    )
]
