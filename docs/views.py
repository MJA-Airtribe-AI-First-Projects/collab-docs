import uuid
from typing import override

from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import (
    MethodNotAllowed,
    PermissionDenied,
    ValidationError as DRFValidationError,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from .error_constants import (
    NOT_FOUND_ERROR_CODE,
    NOT_FOUND_ERROR_MESSAGE,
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
from .models import (
    AuditLog,
    AuthSession,
    Comment,
    Document,
    DocumentVersion,
    Tag,
    User,
    Workspace,
    WorkspaceMember,
)
from .serializers import (
    AuditLogSerializer,
    CommentSerializer,
    DocumentSerializer,
    DocumentVersionSerializer,
    TagSerializer,
    UserSerializer,
    WorkspaceMemberDetailSerializer,
    WorkspaceMemberSerializer,
    WorkspaceSerializer,
)


def _workspace_membership(user, workspace):
    return WorkspaceMember.objects.filter(user=user, workspace=workspace).first()


def _require_workspace_member(user, workspace, roles=None):
    membership = _workspace_membership(user, workspace)
    if membership is None or (roles is not None and membership.role not in roles):
        raise PermissionDenied("You do not have permission to perform this action in the workspace.")
    return membership


EDIT_ROLES = (WorkspaceMember.Role.ADMIN, WorkspaceMember.Role.EDITOR)
ADMIN_ROLES = (WorkspaceMember.Role.ADMIN,)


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
    queryset = Workspace.objects.select_related("owner").annotate(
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
    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "create":
            queryset = queryset.filter(members__user=self.request.user).distinct()
        return queryset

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

    @action(detail=True, methods=["get"], url_path="summary")
    def summary(self, request, *args, **kwargs):
        workspace = self.get_object()
        document_stats = Document.objects.filter(
            workspace_id=workspace.pk
        ).aggregate(
            document_count=Count("id", distinct=True),
            total_comments=Count("comments", distinct=True),
        )
        return Response(
            {
                "document_count": document_stats["document_count"],
                "member_count": workspace.member_count,
                "total_comments": document_stats["total_comments"],
            }
        )

    @action(detail=True, methods=["get", "post"], url_path="members")
    def add_member(self, request, *args, **kwargs):
        workspace = self.get_object()
        if request.method == "GET":
            _require_workspace_member(request.user, workspace)
            memberships = workspace.members.select_related("user").all()
            return Response(WorkspaceMemberDetailSerializer(memberships, many=True).data)

        _require_workspace_member(request.user, workspace, ADMIN_ROLES)

        serializer = WorkspaceMemberSerializer(
            data=request.data,
            context={**self.get_serializer_context(), "workspace": workspace},
        )
        if not serializer.is_valid():
            details = serializer_errors_to_details(serializer.errors)
            if any(
                detail["field"] == "user"
                and detail["issue"] == "This user is already a member of the workspace."
                for detail in details
            ):
                return error_response(
                    "DUPLICATE_MEMBER",
                    "Workspace membership already exists.",
                    details,
                    status.HTTP_409_CONFLICT,
                )
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                details,
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            # The database constraint also protects against simultaneous duplicate requests.
            with transaction.atomic():
                membership = serializer.save()
        except IntegrityError:
            member_user = serializer.validated_data["user"]
            if WorkspaceMember.objects.filter(
                workspace=workspace, user=member_user
            ).exists():
                return error_response(
                    "DUPLICATE_MEMBER",
                    "Workspace membership already exists.",
                    [{"field": "user", "issue": "This user is already a member of the workspace."}],
                    status.HTTP_409_CONFLICT,
                )
            raise

        return Response(
            WorkspaceMemberSerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class DocumentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class AuditLogPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class DocumentViewSet(ModelViewSet):
    http_method_names = ["get", "post", "put", "head", "options"]
    queryset = Document.objects.select_related("workspace", "created_by")
    serializer_class = DocumentSerializer
    pagination_class = DocumentPagination

    @override
    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = queryset.filter(
            workspace__members__user=self.request.user
        ).distinct()
        if self.action == "list":
            queryset = queryset.prefetch_related(
                Prefetch(
                    "versions",
                    queryset=DocumentVersion.objects.select_related("saved_by"),
                )
            )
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
        ).select_related("saved_by").order_by("version_number")
        return Response(DocumentVersionSerializer(versions, many=True).data)

    @action(detail=True, methods=["post"], url_path="tags")
    def add_tags(self, request, *args, **kwargs):
        document = self.get_object()
        _require_workspace_member(request.user, document.workspace, EDIT_ROLES)
        tag_ids = request.data.get("tag_ids") if isinstance(request.data, dict) else None
        if not isinstance(tag_ids, list) or not tag_ids:
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "tag_ids", "issue": "Provide a non-empty list of tag IDs."}],
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            requested_ids = list(
                dict.fromkeys(uuid.UUID(str(tag_id)) for tag_id in tag_ids)
            )
        except (AttributeError, TypeError, ValueError):
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "tag_ids", "issue": "Every tag ID must be a valid UUID."}],
                status.HTTP_400_BAD_REQUEST,
            )

        tags_by_id = {
            tag.pk: tag for tag in Tag.objects.filter(pk__in=requested_ids)
        }
        missing_ids = [tag_id for tag_id in requested_ids if tag_id not in tags_by_id]
        if missing_ids:
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "tag_ids", "issue": "One or more tags do not exist."}],
                status.HTTP_400_BAD_REQUEST,
            )

        tags = [tags_by_id[tag_id] for tag_id in requested_ids]
        document.tags.add(*tags)
        return Response(
            {
                "document_id": str(document.pk),
                "tags": [{"id": str(tag.pk), "name": tag.name} for tag in tags],
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="stats")
    def stats(self, request, *args, **kwargs):
        document = self.get_object()
        try:
            stats = Document.objects.filter(pk=document.pk).annotate(
                version_count=Count("versions", distinct=True),
                contributor_count=Count("versions__saved_by", distinct=True),
                comment_count=Count("comments", distinct=True),
            ).values(
                "version_count", "contributor_count", "comment_count"
            ).get()
        except Document.DoesNotExist:
            return error_response(
                NOT_FOUND_ERROR_CODE,
                NOT_FOUND_ERROR_MESSAGE,
                [],
                status.HTTP_404_NOT_FOUND,
            )
        return Response(stats)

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

        _require_workspace_member(request.user, serializer.validated_data["workspace"], EDIT_ROLES)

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
        _require_workspace_member(request.user, document.workspace, EDIT_ROLES)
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


class TagViewSet(ModelViewSet):
    http_method_names = ["post", "head", "options"]
    queryset = Tag.objects.all()
    serializer_class = TagSerializer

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

        try:
            with transaction.atomic():
                tag = serializer.save()
        except IntegrityError:
            name = serializer.validated_data["name"]
            if Tag.objects.filter(name=name).exists():
                return error_response(
                    VALIDATION_ERROR_CODE,
                    VALIDATION_ERROR_MESSAGE,
                    [{"field": "name", "issue": "A tag with this name already exists."}],
                    status.HTTP_400_BAD_REQUEST,
                )
            raise

        headers = self.get_success_headers(serializer.data)
        return Response(
            self.get_serializer(tag).data,
            status=status.HTTP_201_CREATED,
            headers=headers,
        )


class CommentViewSet(ModelViewSet):
    http_method_names = ["get", "post", "head", "options"]
    queryset = Comment.objects.select_related("document", "parent", "author")
    serializer_class = CommentSerializer

    @override
    def get_queryset(self):
        return super().get_queryset().filter(
            document__workspace__members__user=self.request.user
        ).distinct()

    @override
    def list(self, request, *args, **kwargs):
        document_param = request.query_params.get("document")
        if not document_param:
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "document", "issue": "A document ID query parameter is required."}],
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            document_id = uuid.UUID(document_param)
        except (AttributeError, TypeError, ValueError):
            return error_response(
                VALIDATION_ERROR_CODE,
                VALIDATION_ERROR_MESSAGE,
                [{"field": "document", "issue": "The document ID must be a valid UUID."}],
                status.HTTP_400_BAD_REQUEST,
            )

        document_exists = Document.objects.filter(pk=document_id).values_list(
            "pk", flat=True
        ).exists()
        if not document_exists:
            return error_response(
                NOT_FOUND_ERROR_CODE,
                NOT_FOUND_ERROR_MESSAGE,
                [],
                status.HTTP_404_NOT_FOUND,
            )

        document = Document.objects.select_related("workspace").get(pk=document_id)
        _require_workspace_member(request.user, document.workspace)

        comments = list(
            Comment.objects.filter(document_id=document_id)
            .select_related("document", "parent", "author")
            .order_by("created_at", "id")
        )
        comments_by_parent = {}
        top_level_comments = []
        for comment in comments:
            if comment.parent_id is None:
                top_level_comments.append(comment)
            else:
                comments_by_parent.setdefault(comment.parent_id, []).append(comment)

        serializer = self.get_serializer(
            top_level_comments,
            many=True,
            context={
                **self.get_serializer_context(),
                "comments_by_parent": comments_by_parent,
            },
        )
        return Response(serializer.data)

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

        _require_workspace_member(
            request.user, serializer.validated_data["document"].workspace
        )

        comment = serializer.save(author=request.user)
        return Response(
            self.get_serializer(comment).data,
            status=status.HTTP_201_CREATED,
        )


class AuditLogViewSet(ModelViewSet):
    http_method_names = ["get", "head", "options"]
    queryset = AuditLog.objects.select_related("actor").order_by("-timestamp", "-id")
    serializer_class = AuditLogSerializer
    pagination_class = AuditLogPagination

    @override
    def get_queryset(self):
        queryset = super().get_queryset()
        query_params = self.request.query_params

        actor_id = query_params.get("actor_id")
        if actor_id:
            try:
                actor_id = uuid.UUID(actor_id)
            except (AttributeError, TypeError, ValueError):
                raise DRFValidationError(
                    {"actor_id": "Must be a valid UUID."}
                )
            queryset = queryset.filter(actor_id=actor_id)

        date_filters = {}
        for parameter, lookup in (
            ("start_date", "timestamp__date__gte"),
            ("end_date", "timestamp__date__lte"),
        ):
            date_value = query_params.get(parameter)
            if not date_value:
                continue
            try:
                parsed_date = parse_date(date_value)
            except ValueError:
                parsed_date = None
            if parsed_date is None:
                raise DRFValidationError(
                    {parameter: "Use an ISO date in YYYY-MM-DD format."}
                )
            date_filters[lookup] = parsed_date

        start_date = date_filters.get("timestamp__date__gte")
        end_date = date_filters.get("timestamp__date__lte")
        if start_date and end_date and start_date > end_date:
            raise DRFValidationError(
                {"end_date": "Must be on or after start_date."}
            )
        return queryset.filter(**date_filters)
