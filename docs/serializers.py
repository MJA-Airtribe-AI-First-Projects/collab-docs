import re

from rest_framework import serializers

from .models import User, Workspace


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone",
            "created_at",
        )
        # IDs and timestamps are assigned by the model, not accepted from API input.
        read_only_fields = ("id", "created_at")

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

