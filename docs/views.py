from typing import override

from rest_framework import status
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from .error_constants import (
    VALIDATION_ERROR_CODE,
    VALIDATION_ERROR_MESSAGE,
)
from .errors import error_response, serializer_errors_to_details
from .models import User
from .serializers import UserSerializer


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
