from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import AuditLog, Document


@receiver(pre_save, sender=Document)
def remember_document_create_state(sender, instance, raw=False, **kwargs):
    # Django clears _state.adding before post_save runs, so capture it beforehand.
    if not raw:
        instance._audit_was_adding = instance._state.adding


# Record an audit entry after every document insert or update.
@receiver(post_save, sender=Document)
def create_document_audit_log(sender, instance, raw=False, **kwargs):
    if raw:
        return

    was_adding = getattr(instance, "_audit_was_adding", instance._state.adding)
    action = "created" if was_adding else "updated"

    # Keep the document UUID as text so audit logs can reference any model type.
    AuditLog.objects.create(
        actor_id=getattr(instance, "_audit_actor_id", instance.created_by_id),
        action=action,
        model_name="Document",
        object_id=str(instance.pk),
    )
    instance.__dict__.pop("_audit_was_adding", None)
    instance.__dict__.pop("_audit_actor_id", None)
