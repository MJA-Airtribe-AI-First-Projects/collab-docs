import re

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import (
    AuditLog,
    Comment,
    Document,
    DocumentVersion,
    Tag,
    User,
    Workspace,
    WorkspaceMember,
)


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    password = serializers.CharField(write_only=True, min_length=8, trim_whitespace=False)

    class Meta:
        model = User
        fields = (
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone",
            "password",
            "created_at",
        )
        # IDs and timestamps are assigned by the model, not accepted from API input.
        read_only_fields = ("id", "created_at")

    def create(self, validated_data):
        raw_password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(raw_password)
        user.save()
        return user

    def get_full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip()

    def validate_first_name(self, value):
        if not value:
            raise serializers.ValidationError("First name cannot be blank.")
        return value

    def validate_last_name(self, value):
        if not value:
            raise serializers.ValidationError("Last name cannot be blank.")
        return value

    def validate_phone(self, value):
        # Require 7 to 15 digits, optionally prefixed with a plus sign.
        if not re.fullmatch(r"\+?[1-9]\d{6,14}", value):
            raise serializers.ValidationError(
                "Enter a valid phone number in international format (7 to 15 digits)."
            )
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_email(self, value):
        # Normalize email addresses and prevent duplicates regardless of letter case.
        value = value.lower()
        users_with_email = User.objects.filter(email__iexact=value)
        # Exclude the current user so an unchanged email remains valid on update.
        if self.instance is not None:
            users_with_email = users_with_email.exclude(pk=self.instance.pk)
        if users_with_email.exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value


class WorkspaceSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Workspace
        fields = (
            "id", "name", "owner", "is_active", "created_at",
            "member_count"
        )
        read_only_fields = (
            "id", "is_active", "created_at", "member_count"
        )

    def validate_name(self, value):
        if Workspace.objects.filter(name__iexact=value).exists():
            raise serializers.ValidationError(
                "A workspace with this name already exists."
            )
        return value


class WorkspaceMemberSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        error_messages={
            "does_not_exist": "No user exists with this ID.",
            "incorrect_type": "User ID must be a UUID.",
        },
    )

    class Meta:
        model = WorkspaceMember
        fields = ("id", "user", "role", "joined_at")
        read_only_fields = ("id", "joined_at")

    def validate_user(self, user):
        workspace = self.context["workspace"]
        if WorkspaceMember.objects.filter(workspace=workspace, user=user).exists():
            raise serializers.ValidationError(
                "This user is already a member of the workspace."
            )
        return user

    def validate_role(self, value):
        if value not in WorkspaceMember.Role.values:
            raise serializers.ValidationError(
                "Role must be one of: admin, editor, viewer."
            )
        return value

    def create(self, validated_data):
        return WorkspaceMember.objects.create(
            workspace=self.context["workspace"], **validated_data
        )


class WorkspaceMemberDetailSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = WorkspaceMember
        fields = ("id", "user", "role", "joined_at")


class DocumentVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentVersion
        fields = ("id", "version_number", "content", "saved_by", "saved_at")


class DocumentSerializer(serializers.ModelSerializer):
    versions = DocumentVersionSerializer(many=True, read_only=True)

    class Meta:
        model = Document
        fields = (
            "id", "title", "content", "workspace", "created_by", "status",
            "updated_at", "versions",
        )
        read_only_fields = ("id", "created_by", "updated_at", "versions")

    def validate_workspace(self, value):
        if self.instance is not None and value.pk != self.instance.workspace_id:
            raise serializers.ValidationError(
                "Workspace cannot be changed after document creation."
            )
        return value


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ("id", "name")
        read_only_fields = ("id",)


class CommentSerializer(serializers.ModelSerializer):
    parent = serializers.PrimaryKeyRelatedField(
        queryset=Comment.objects.select_related("document"),
        required=False,
        allow_null=True,
    )
    replies = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = (
            "id", "document", "author", "content", "parent", "replies",
            "created_at",
        )
        read_only_fields = ("id", "author", "created_at", "replies")

    def validate(self, attrs):
        parent = attrs.get("parent")
        document = attrs["document"]
        if parent is not None and parent.document_id != document.pk:
            raise serializers.ValidationError(
                {"parent": "The parent comment must belong to the same document."}
            )
        return attrs

    def get_replies(self, obj):
        comments_by_parent = self.context.get("comments_by_parent")
        if comments_by_parent is None:
            replies = obj.replies.select_related("document", "parent", "author").all()
        else:
            replies = comments_by_parent.get(obj.pk, [])
        return CommentSerializer(replies, many=True, context=self.context).data


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ("id", "actor", "action", "model_name", "object_id", "timestamp")

