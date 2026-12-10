import uuid

from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.models import Max

# Accept E.164-style numbers with 7 to 15 digits and an optional leading plus.
phone_validator = RegexValidator(
    regex=r"^\+?[1-9]\d{6,14}$",
    message="Enter a valid phone number in international format (7 to 15 digits).",
)


class User(models.Model):
    # Generate an immutable UUID for each user instead of relying on sequential IDs.
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    email = models.EmailField(max_length=254, unique=True)
    phone = models.CharField(max_length=16, unique=True, validators=[phone_validator])
    password = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def set_password(self, raw_password):
        from django.contrib.auth.hashers import make_password

        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        from django.contrib.auth.hashers import check_password

        return check_password(raw_password, self.password)

    def __str__(self):
        return self.email


class AuthSession(models.Model):
    """Server-side refresh session; revocation invalidates its access tokens too."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auth_sessions")
    refresh_jti = models.UUIDField(unique=True, default=uuid.uuid4)
    refresh_expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Workspace(models.Model):
    # Workspaces use UUIDs to keep identifiers consistent with users.
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )
    name = models.CharField(max_length=255)
    owner = models.ForeignKey(
        User,
        # A workspace cannot outlive its owner account.
        on_delete=models.CASCADE,
        related_name="owned_workspaces"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                # A new workspace always starts with its owner as an admin member.
                WorkspaceMember.objects.create(
                    workspace=self,
                    user=self.owner,
                    role=WorkspaceMember.Role.ADMIN,
                )

    def __str__(self):
        return self.name


class WorkspaceMember(models.Model):
    # Membership roles determine what a user can do in a workspace.
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        EDITOR = "editor", "Editor"
        VIEWER = "viewer", "Viewer"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )
    workspace = models.ForeignKey(
        Workspace,
        # Documents belong to a workspace and are removed with it.
        on_delete=models.CASCADE,
        related_name="members"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="workspace_memberships"
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.VIEWER
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # A user can have only one membership in each workspace.
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="unique_workspace_member"
            )
        ]

    def __str__(self):
        return f"{self.user.email} - {self.workspace.name}"


class Document(models.Model):
    # Document lifecycle states used by the API and workspace members.
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    title = models.CharField(max_length=255)

    content = models.TextField()

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="documents"
    )

    created_by = models.ForeignKey(
        User,
        # Preserve documents when their creator account is removed.
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_documents"
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT
    )

    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, saved_by=None, **kwargs):
        is_new = self._state.adding
        audit_actor = saved_by or self.created_by
        self._audit_actor_id = audit_actor.pk if audit_actor else None
        with transaction.atomic():
            if not is_new:
                # Lock the document so concurrent saves receive distinct version numbers.
                Document.objects.select_for_update().get(pk=self.pk)

            super().save(*args, **kwargs)

            if is_new:
                # A newly created document has no row to lock until after its first save.
                Document.objects.select_for_update().get(pk=self.pk)

            # Keep version numbers increasing even if an older version was deleted.
            latest_version = self.versions.aggregate(
                latest=Max("version_number")
            )["latest"]
            version_number = (latest_version or 0) + 1

            # Record the saved content and the user responsible for this version.
            DocumentVersion.objects.create(
                document=self,
                content=self.content,
                version_number=version_number,
                saved_by=saved_by or self.created_by
            )

    def __str__(self):
        return self.title


class DocumentVersion(models.Model):
    # Each row is an immutable snapshot created when its document is saved.
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="versions"
    )

    content = models.TextField()

    version_number = models.PositiveIntegerField()

    saved_by = models.ForeignKey(
        User,
        # Keep version history if the user who saved it is removed.
        on_delete=models.SET_NULL,
        null=True,
        related_name="saved_document_versions"
    )

    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "version_number"]
        constraints = [
            # Version numbers must be unique within each document's history.
            models.UniqueConstraint(
                fields=["document", "version_number"],
                name="unique_document_version"
            )
        ]

    def __str__(self):
        return f"{self.document.title} - Version {self.version_number}"

class Comment(models.Model):
    # Comments can form reply threads through the optional self-reference below.

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="comments"
    )

    author = models.ForeignKey(
        User,
        # Retain the comment when its author account is removed.
        on_delete=models.SET_NULL,
        null=True,
        related_name="comments"
    )

    content = models.TextField()

    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        # Keep replies if a parent comment is deleted by clearing this link.
        on_delete=models.SET_NULL,
        related_name="replies"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Comment on {self.document.title}"

class Tag(models.Model):
    # Tags can be shared by many documents, and documents can have many tags.

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    name = models.CharField(
        max_length=100,
        unique=True
    )

    documents = models.ManyToManyField(
        Document,
        related_name="tags",
        # Tags are optional and may be attached to many documents.
        blank=True
    )

    def __str__(self):
        return self.name

class AuditLog(models.Model):
    # Store document actions even if the acting user is later deleted.

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="audit_logs"
    )

    action = models.CharField(max_length=50)

    model_name = models.CharField(max_length=100)

    object_id = models.CharField(max_length=100)

    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.action} - {self.model_name} - {self.object_id}"
