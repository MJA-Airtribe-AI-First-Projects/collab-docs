"""Endpoint tests for the public CollabDocs API."""

import uuid

from django.urls import reverse
from rest_framework.test import APITestCase

from .jwt_auth import create_session_token_pair
from .models import (
    AuditLog,
    AuthSession,
    Comment,
    Document,
    Tag,
    User,
    Workspace,
    WorkspaceMember,
)


class APITestBase(APITestCase):
    password = "Strong-test-password-42!"

    def make_user(self, email="owner@example.com", phone="14155550101"):
        user = User(
            first_name="Test",
            last_name="User",
            email=email,
            phone=phone,
        )
        user.set_password(self.password)
        user.save()
        return user

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def setUp(self):
        self.owner = self.make_user()
        self.workspace = Workspace.objects.create(name="Engineering", owner=self.owner)
        self.document = Document.objects.create(
            title="API guide",
            content="First draft",
            workspace=self.workspace,
            created_by=self.owner,
        )
        self.authenticate(self.owner)


class AuthenticationAPITests(APITestCase):
    password = APITestBase.password

    def setUp(self):
        user = User(
            first_name="Test",
            last_name="User",
            email="login@example.com",
            phone="14155550102",
        )
        user.set_password(self.password)
        user.save()
        self.user = user

    def test_login_returns_access_and_refresh_tokens(self):
        response = self.client.post(
            reverse("auth-login"),
            {"email": "LOGIN@example.com", "password": APITestBase.password},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(AuthSession.objects.filter(user=self.user).count(), 1)

    def test_login_rejects_invalid_credentials_and_missing_fields(self):
        invalid = self.client.post(
            reverse("auth-login"),
            {"email": self.user.email, "password": "wrong"},
            format="json",
        )
        missing = self.client.post(reverse("auth-login"), {}, format="json")
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(missing.status_code, 400)

    def test_refresh_rotates_refresh_token_and_rejects_reuse(self):
        tokens = create_session_token_pair(self.user)
        refreshed = self.client.post(
            reverse("auth-refresh"), {"refresh": tokens["refresh"]}, format="json"
        )
        reused = self.client.post(
            reverse("auth-refresh"), {"refresh": tokens["refresh"]}, format="json"
        )
        self.assertEqual(refreshed.status_code, 200)
        self.assertNotEqual(refreshed.data["refresh"], tokens["refresh"])
        self.assertEqual(reused.status_code, 401)

    def test_refresh_requires_token(self):
        self.assertEqual(
            self.client.post(reverse("auth-refresh"), {}, format="json").status_code,
            400,
        )

    def test_logout_revokes_current_session(self):
        tokens = create_session_token_pair(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.post(reverse("auth-logout"))
        self.assertEqual(response.status_code, 204)
        self.assertIsNotNone(AuthSession.objects.get(user=self.user).revoked_at)


class UserAPITests(APITestBase):
    def test_registers_user_and_hashes_password(self):
        response = self.client.post(
            reverse("user-list"),
            {
                "first_name": "New",
                "last_name": "Member",
                "email": "NEW@example.com",
                "phone": "+14155550103",
                "password": self.password,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.check_password(self.password))
        self.assertNotIn("password", response.data)

    def test_registration_validation_and_duplicate_email(self):
        invalid = self.client.post(reverse("user-list"), {}, format="json")
        duplicate = self.client.post(
            reverse("user-list"),
            {
                "first_name": "Other",
                "last_name": "User",
                "email": self.owner.email.upper(),
                "phone": "14155550109",
                "password": self.password,
            },
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(duplicate.status_code, 400)

    def test_user_detail_requires_authentication_and_list_is_disabled(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(reverse("user-detail", args=[self.owner.pk])).status_code, 401)
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.get(reverse("user-list")).status_code, 405)
        self.assertEqual(self.client.get(reverse("user-detail", args=[self.owner.pk])).status_code, 200)


class WorkspaceAPITests(APITestBase):
    def test_create_workspace_creates_owner_admin_membership(self):
        response = self.client.post(
            reverse("workspace-list"),
            {"name": "Research", "owner": str(self.owner.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        workspace = Workspace.objects.get(pk=response.data["id"])
        self.assertEqual(workspace.owner, self.owner)
        self.assertEqual(
            WorkspaceMember.objects.get(workspace=workspace, user=self.owner).role,
            WorkspaceMember.Role.ADMIN,
        )

    def test_workspace_create_validation_and_private_list(self):
        self.assertEqual(
            self.client.post(reverse("workspace-list"), {}, format="json").status_code,
            400,
        )
        self.assertEqual(self.client.get(reverse("workspace-list")).status_code, 405)
        self.assertEqual(
            self.client.get(reverse("workspace-detail", args=[self.workspace.pk])).status_code,
            200,
        )

    def test_workspace_summary_counts_documents_members_and_comments(self):
        Comment.objects.create(document=self.document, author=self.owner, content="Looks good")
        response = self.client.get(
            reverse("workspace-summary", args=[self.workspace.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"document_count": 1, "member_count": 1, "total_comments": 1})

    def test_add_and_list_members_and_reject_duplicate(self):
        member = self.make_user("member@example.com", "14155550104")
        url = reverse("workspace-add-member", args=[self.workspace.pk])
        created = self.client.post(
            url, {"user": str(member.pk), "role": "editor"}, format="json"
        )
        duplicate = self.client.post(
            url, {"user": str(member.pk), "role": "editor"}, format="json"
        )
        listed = self.client.get(url)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 2)

    def test_non_admin_cannot_add_workspace_member(self):
        editor = self.make_user("editor@example.com", "14155550105")
        WorkspaceMember.objects.create(
            workspace=self.workspace, user=editor, role=WorkspaceMember.Role.EDITOR
        )
        self.authenticate(editor)
        response = self.client.post(
            reverse("workspace-add-member", args=[self.workspace.pk]),
            {"user": str(self.owner.pk), "role": "viewer"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)


class DocumentAPITests(APITestBase):
    def test_create_document_creates_first_version(self):
        response = self.client.post(
            reverse("document-list"),
            {"title": "New doc", "content": "Initial", "workspace": str(self.workspace.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        document = Document.objects.get(pk=response.data["id"])
        self.assertEqual(document.versions.count(), 1)
        self.assertEqual(document.versions.get().saved_by, self.owner)

    def test_document_validation_and_viewer_cannot_create(self):
        invalid = self.client.post(reverse("document-list"), {}, format="json")
        viewer = self.make_user("viewer@example.com", "14155550106")
        WorkspaceMember.objects.create(
            workspace=self.workspace, user=viewer, role=WorkspaceMember.Role.VIEWER
        )
        self.authenticate(viewer)
        forbidden = self.client.post(
            reverse("document-list"),
            {"title": "No", "content": "No", "workspace": str(self.workspace.pk)},
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(forbidden.status_code, 403)

    def test_list_filtering_search_and_pagination(self):
        other = Document.objects.create(
            title="Release notes", content="Published", workspace=self.workspace,
            created_by=self.owner, status=Document.Status.PUBLISHED,
        )
        tag = Tag.objects.create(name="python")
        other.tags.add(tag)
        response = self.client.get(reverse("document-list"), {"search": "release", "tag": "py"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(other.pk))
        self.assertEqual(
            self.client.get(reverse("document-list"), {"status": "published"}).data["count"],
            1,
        )

    def test_update_creates_next_version_and_detail_read_is_disabled(self):
        response = self.client.put(
            reverse("document-detail", args=[self.document.pk]),
            {"title": self.document.title, "content": "Revised", "workspace": str(self.workspace.pk),
             "status": "draft"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.document.versions.count(), 2)
        self.assertEqual(self.document.versions.order_by("version_number").last().content, "Revised")
        self.assertEqual(self.client.get(reverse("document-detail", args=[self.document.pk])).status_code, 405)

    def test_versions_stats_and_tag_assignment(self):
        tag = Tag.objects.create(name="backend")
        added = self.client.post(
            reverse("document-add-tags", args=[self.document.pk]),
            {"tag_ids": [str(tag.pk)]}, format="json",
        )
        versions = self.client.get(reverse("document-versions", args=[self.document.pk]))
        stats = self.client.get(reverse("document-stats", args=[self.document.pk]))
        self.assertEqual(added.status_code, 200)
        self.assertEqual(versions.status_code, 200)
        self.assertEqual(len(versions.data), 1)
        self.assertEqual(stats.data, {"version_count": 1, "contributor_count": 1, "comment_count": 0})

    def test_tag_assignment_validation_and_viewer_denied(self):
        bad = self.client.post(
            reverse("document-add-tags", args=[self.document.pk]), {"tag_ids": []}, format="json"
        )
        viewer = self.make_user("readonly@example.com", "14155550107")
        WorkspaceMember.objects.create(workspace=self.workspace, user=viewer, role="viewer")
        self.authenticate(viewer)
        forbidden = self.client.post(
            reverse("document-add-tags", args=[self.document.pk]), {"tag_ids": [str(uuid.uuid4())]}, format="json"
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(forbidden.status_code, 403)


class TagAPITests(APITestBase):
    def test_create_tag_and_validate_duplicate(self):
        created = self.client.post(reverse("tag-list"), {"name": "planning"}, format="json")
        duplicate = self.client.post(reverse("tag-list"), {"name": "planning"}, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(self.client.get(reverse("tag-list")).status_code, 405)


class CommentAPITests(APITestBase):
    def test_create_comment_and_nested_comment_list(self):
        created = self.client.post(
            reverse("comment-list"),
            {"document": str(self.document.pk), "content": "Question"}, format="json",
        )
        reply = self.client.post(
            reverse("comment-list"),
            {"document": str(self.document.pk), "content": "Answer", "parent": created.data["id"]},
            format="json",
        )
        listed = self.client.get(reverse("comment-list"), {"document": str(self.document.pk)})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(reply.status_code, 201)
        self.assertEqual(len(listed.data), 1)
        self.assertEqual(len(listed.data[0]["replies"]), 1)

    def test_comment_list_requires_document_and_rejects_invalid_id(self):
        self.assertEqual(self.client.get(reverse("comment-list")).status_code, 400)
        self.assertEqual(
            self.client.get(reverse("comment-list"), {"document": "bad-id"}).status_code,
            400,
        )

    def test_comment_validation_rejects_parent_from_other_document(self):
        parent = Comment.objects.create(document=self.document, author=self.owner, content="Parent")
        other = Document.objects.create(
            title="Other", content="", workspace=self.workspace, created_by=self.owner
        )
        response = self.client.post(
            reverse("comment-list"),
            {"document": str(other.pk), "content": "Wrong thread", "parent": str(parent.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)


class AuditLogAPITests(APITestBase):
    def test_audit_log_list_and_filters(self):
        # The shared fixture's document creation emits an audit record for owner.
        AuditLog.objects.all().delete()
        AuditLog.objects.create(actor=self.owner, action="created", model_name="Document",
                                object_id=str(self.document.pk))
        other = self.make_user("actor@example.com", "14155550108")
        AuditLog.objects.create(actor=other, action="updated", model_name="Document", object_id=str(self.document.pk))
        response = self.client.get(reverse("audit-log-list"), {"actor_id": str(self.owner.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_audit_log_rejects_invalid_filters_and_is_read_only(self):
        invalid_uuid = self.client.get(reverse("audit-log-list"), {"actor_id": "bad"})
        invalid_date = self.client.get(reverse("audit-log-list"), {"start_date": "yesterday"})
        forbidden = self.client.post(reverse("audit-log-list"), {}, format="json")
        self.assertEqual(invalid_uuid.status_code, 400)
        self.assertEqual(invalid_date.status_code, 400)
        self.assertEqual(forbidden.status_code, 405)
