import uuid

from django.core.validators import RegexValidator
from django.db import models, transaction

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
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class Workspace(models.Model):
    # Workspace identifiers use UUIDs for consistency with user identifiers.
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )
    name = models.CharField(max_length=255)
    owner = models.ForeignKey(
        User,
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
                # Create the owner's admin membership atomically with the workspace.
                WorkspaceMember.objects.create(
                    workspace=self,
                    user=self.owner,
                    role=WorkspaceMember.Role.ADMIN,
                )

    def __str__(self):
        return self.name


class WorkspaceMember(models.Model):
    # Roles are restricted to the supported workspace permission levels.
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
