from typing import override

from django.db.models import Count
from rest_framework import status
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from .error_constants import (
    VALIDATION_ERROR_CODE,
    VALIDATION_ERROR_MESSAGE,
)
from .errors import error_response, serializer_errors_to_details
from .models import User, Workspace
from .serializers import UserSerializer, WorkspaceSerializer


class UserViewSet(ModelViewSet):
    http_method_names = ["get", "post", "head", "options"]
    queryset = User.objects.all().order_by("created_at")
    serializer_class = UserSerializer
    # Detail routes such as GET /api/users/<id>/ use the user's UUID.
    lookup_field = "id"

    @override
    def list(self, request, *args, **kwargs):
        # Keep user collection data private while allowing retrieval by UUID.
        raise MethodNotAllowed("GET")

    @override
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        # Return validation errors in the API's standard error envelope.
        if not serializer.is_valid():
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                serializer_errors_to_details(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )

        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)


class WorkspaceViewSet(ModelViewSet):
    http_method_names = ["post", "get", "head", "options"]
    # Annotate once so workspace detail responses include the membership count.
    queryset = Workspace.objects.annotate(
        member_count=Count("members", distinct=True),
    )
    serializer_class = WorkspaceSerializer
    lookup_field = "id"
    lookup_url_kwarg = "pk"

    @override
    def list(self, request, *args, **kwargs):
        # Workspaces can be fetched individually, but the collection stays private.
        raise MethodNotAllowed("GET")

    @override
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            # Keep workspace errors consistent with the rest of the API.
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                serializer_errors_to_details(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )

        # Workspace.save() atomically creates the workspace and owner membership.
        self.perform_create(serializer)

        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)
