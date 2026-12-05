import uuid
from typing import override

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from .error_constants import (
    VALIDATION_ERROR_CODE,
    VALIDATION_ERROR_MESSAGE,
)
from .errors import error_response, serializer_errors_to_details
from .jwt_auth import (
    ACCESS_TOKEN_LIFETIME,
    REFRESH_TOKEN_LIFETIME,
    SessionJWTAuthentication,
    _token_claims,
    create_session_token_pair,
    decode_token,
    encode_token,
)
from .models import AuthSession, Document, User, Workspace
from .serializers import (
    DocumentSerializer,
    DocumentVersionSerializer,
    UserSerializer,
    WorkspaceMemberDetailSerializer,
    WorkspaceMemberSerializer,
    WorkspaceSerializer,
)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get("email")
        password = request.data.get("password")
        if not isinstance(email, str) or not isinstance(password, str):
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "credentials", "issue": "Email and password are required."}],
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(email__iexact=email.strip())
        except User.DoesNotExist:
            user = None
        if user is None or not user.check_password(password):
            return error_response(
                "AUTHENTICATION_FAILED",
                "Invalid email or password.",
                [],
                status.HTTP_401_UNAUTHORIZED,
            )
        return Response(create_session_token_pair(user), status=status.HTTP_200_OK)


class RefreshView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not isinstance(refresh_token, str):
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "refresh", "issue": "A refresh token is required."}],
                status.HTTP_400_BAD_REQUEST,
            )

        claims = decode_token(refresh_token, "refresh")
        with transaction.atomic():
            try:
                session = AuthSession.objects.select_for_update().select_related("user").get(
                    pk=claims["sid"], user_id=claims["sub"], revoked_at__isnull=True
                )
            except AuthSession.DoesNotExist:
                return error_response(
                    "AUTHENTICATION_FAILED", "Refresh session is invalid or revoked.", [],
                    status.HTTP_401_UNAUTHORIZED,
                )

            if (
                    str(session.refresh_jti) != claims["jti"]
                    or session.refresh_expires_at <= timezone.now()
            ):
                return error_response(
                    "AUTHENTICATION_FAILED", "Refresh token is expired or already used.", [],
                    status.HTTP_401_UNAUTHORIZED,
                )

            refresh_jti = uuid.uuid4()
            session.refresh_jti = refresh_jti
            session.refresh_expires_at = timezone.now() + REFRESH_TOKEN_LIFETIME
            session.save(update_fields=("refresh_jti", "refresh_expires_at"))
            access_claims = _token_claims(
                session.user, session, "access", ACCESS_TOKEN_LIFETIME
            )
            new_refresh_claims = _token_claims(
                session.user, session, "refresh", REFRESH_TOKEN_LIFETIME, refresh_jti
            )
            tokens = {
                "access": encode_token(access_claims),
                "refresh": encode_token(new_refresh_claims),
            }
        return Response(tokens, status=status.HTTP_200_OK)


class LogoutView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        session_id = request.auth["sid"]
        AuthSession.objects.filter(pk=session_id, revoked_at__isnull=True).update(
            revoked_at=timezone.now()
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserViewSet(ModelViewSet):
    http_method_names = ["get", "post", "head", "options"]
    queryset = User.objects.all().order_by("created_at")
    serializer_class = UserSerializer
    # Detail routes such as GET /api/users/<id>/ use the user's UUID.
    lookup_field = "id"

    def get_permissions(self):
        # Creating a user is the public account-creation endpoint.
        if self.action == "create":
            return [AllowAny()]
        return super().get_permissions()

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

    @action(detail=True, methods=["get", "post"], url_path="members")
    def add_member(self, request, *args, **kwargs):
        workspace = self.get_object()
        if request.method == "GET":
            memberships = workspace.members.select_related("user").all()
            return Response(WorkspaceMemberDetailSerializer(memberships, many=True).data)

        serializer = WorkspaceMemberSerializer(
            data=request.data,
            context={**self.get_serializer_context(), "workspace": workspace},
        )
        if not serializer.is_valid():
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                serializer_errors_to_details(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            # The database constraint also protects against simultaneous duplicate requests.
            with transaction.atomic():
                membership = serializer.save()
        except IntegrityError:
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "user", "issue": "This user is already a member of the workspace."}],
                status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            WorkspaceMemberSerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class DocumentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class DocumentViewSet(ModelViewSet):
    http_method_names = ["get", "post", "put", "head", "options"]
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    pagination_class = DocumentPagination

    @override
    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list":
            return queryset

        query_params = self.request.query_params

        workspace = query_params.get("workspace")
        if workspace:
            queryset = queryset.filter(workspace_id=workspace)

        document_status = query_params.get("status")
        if document_status:
            queryset = queryset.filter(status=document_status)

        tag_name = query_params.get("tag")
        if tag_name:
            queryset = queryset.filter(tags__name__icontains=tag_name)

        search = query_params.get("search")
        if search:
            queryset = queryset.filter(Q(title__icontains=search))

        return queryset.distinct().order_by("-updated_at", "id")

    @override
    def retrieve(self, request, *args, **kwargs):
        # This endpoint exposes the filtered collection, not individual reads.
        raise MethodNotAllowed("GET")

    @action(detail=True, methods=["get"], url_path="versions")
    def versions(self, request, *args, **kwargs):
        document = self.get_object()
        versions = document.versions.filter(
            document_id=document.pk
        ).order_by("version_number")
        return Response(DocumentVersionSerializer(versions, many=True).data)

    @override
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                serializer_errors_to_details(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )

        # Document.save() creates version 1 using the next-version calculation;
        # this outer transaction ensures both rows commit or roll back together.
        with transaction.atomic():
            document = serializer.save(created_by=request.user)

        return Response(
            self.get_serializer(document).data,
            status=status.HTTP_201_CREATED,
        )

    @override
    def update(self, request, *args, **kwargs):
        document = self.get_object()
        serializer = self.get_serializer(document, data=request.data)
        if not serializer.is_valid():
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                serializer_errors_to_details(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )

        # Document.save() creates the next version; keep both writes atomic.
        with transaction.atomic():
            for field, value in serializer.validated_data.items():
                setattr(document, field, value)
            document.save(saved_by=request.user)

        return Response(self.get_serializer(document).data, status=status.HTTP_200_OK)
