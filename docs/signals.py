from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Document, AuditLog


# Record an audit entry after every document insert or update.
@receiver(post_save, sender=Document)
def create_document_audit_log(sender, instance, created, **kwargs):
    # Django's created flag distinguishes a new document from a later save.
    action = "created" if created else "updated"

    # Keep the document UUID as text so audit logs can reference any model type.
    AuditLog.objects.create(
        actor=instance.created_by,
        action=action,
        model_name="Document",
        object_id=str(instance.id)
    )
