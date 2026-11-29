from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import SIWESApplication, SIWESPlacement


@transaction.atomic
def transition_siwes_application(application_id, actor, new_status, information_requested=""):
    application = SIWESApplication.objects.select_for_update().get(pk=application_id)
    transitions = {
        SIWESApplication.Status.SUBMITTED: {
            SIWESApplication.Status.UNDER_REVIEW,
            SIWESApplication.Status.AWAITING_INFORMATION,
            SIWESApplication.Status.APPROVED,
            SIWESApplication.Status.DECLINED,
        },
        SIWESApplication.Status.UNDER_REVIEW: {
            SIWESApplication.Status.AWAITING_INFORMATION,
            SIWESApplication.Status.APPROVED,
            SIWESApplication.Status.DECLINED,
        },
        SIWESApplication.Status.AWAITING_INFORMATION: {
            SIWESApplication.Status.UNDER_REVIEW,
            SIWESApplication.Status.APPROVED,
            SIWESApplication.Status.DECLINED,
        },
        SIWESApplication.Status.APPROVED: {
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
            SIWESApplication.Status.DECLINED,
        },
        SIWESApplication.Status.PLACEMENT_ASSIGNED: {
            SIWESApplication.Status.IN_PROGRESS,
            SIWESApplication.Status.DECLINED,
        },
        SIWESApplication.Status.IN_PROGRESS: {
            SIWESApplication.Status.COMPLETED,
        },
    }
    if new_status not in transitions.get(application.status, set()):
        raise ValidationError(
            {
                "status": (
                    f"Cannot change SIWES application from {application.status} "
                    f"to {new_status}."
                )
            }
        )
    if new_status == SIWESApplication.Status.AWAITING_INFORMATION:
        if not information_requested.strip():
            raise ValidationError(
                {"information_requested": "Explain what information the student must provide."}
            )
    elif new_status == SIWESApplication.Status.PLACEMENT_ASSIGNED:
        if not SIWESPlacement.objects.filter(application=application).exists():
            raise ValidationError(
                {"status": "Create a placement before marking it assigned."}
            )
    elif new_status in {
        SIWESApplication.Status.IN_PROGRESS,
        SIWESApplication.Status.COMPLETED,
    } and not SIWESPlacement.objects.filter(application=application).exists():
        raise ValidationError(
            {"status": "A placement is required for SIWES progress."}
        )

    application.status = new_status
    application.information_requested = (
        information_requested.strip()
        if new_status == SIWESApplication.Status.AWAITING_INFORMATION
        else ""
    )
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.save(
        update_fields=(
            "status",
            "information_requested",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        )
    )
    return application
