from django.core.exceptions import ValidationError
from django.db import transaction

from training.models import (
    CoachMemberLink,
    CoachEstablishment,
    ProgressAssessment,
    ProgressGoal,
    TrainingAuditEvent,
)
from training.permissions import (
    has_training_permission,
    is_member_account,
    validate_actor_coach,
)


@transaction.atomic
def create_progress_assessment(*, client, establishment, coach, actor, **fields):
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    if not has_training_permission(actor, establishment, "manage_training_progress"):
        raise ValidationError({"permission": "La création d'évaluations est réservée aux coachs autorisés."})
    if coach.organization_id != client.organization_id:
        raise ValidationError({"coach_id": "Le coach et le membre appartiennent à des organisations différentes."})
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut enregistrer que ses propres évaluations."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'intervient pas dans cet établissement."})
    if actor.pk != coach.user_id and not has_training_permission(
        actor,
        establishment,
        "manage_training_progress",
    ):
        raise ValidationError({"permission": "Vous ne pouvez pas enregistrer cette évaluation."})
    if actor.pk == coach.user_id and not CoachMemberLink.objects.filter(
        coach=coach,
        client=client,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas affecté à ce coach."})
    assessment = ProgressAssessment(
        organization=client.organization,
        establishment=establishment,
        client=client,
        coach=coach,
        **fields,
    )
    assessment.full_clean()
    assessment.save()
    TrainingAuditEvent.objects.create(
        organization=client.organization,
        establishment=establishment,
        actor=actor,
        entity_type="PROGRESS_ASSESSMENT",
        entity_id=assessment.pk,
        event_type="CREATED",
        new_values={
            "measured_at": assessment.measured_at.isoformat(),
            "body_weight_kg": (
                str(assessment.body_weight_kg)
                if assessment.body_weight_kg is not None
                else None
            ),
            "metric_count": sum(
                getattr(assessment, field) is not None
                for field in (
                    "body_weight_kg",
                    "height_cm",
                    "waist_cm",
                    "chest_cm",
                    "arm_cm",
                    "thigh_cm",
                    "hip_cm",
                    "body_fat_percent",
                )
            ),
        },
    )
    return assessment


@transaction.atomic
def create_progress_goal(*, client, establishment, coach, actor, **fields):
    if not has_training_permission(actor, establishment, "manage_training_progress"):
        raise ValidationError({"permission": "Création d'objectif non autorisée."})
    if client.organization_id != establishment.organization_id:
        raise ValidationError({"client_id": "Organisation incohérente."})
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut créer que ses propres objectifs."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'intervient pas dans cet établissement."})
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    if actor.pk == coach.user_id and not CoachMemberLink.objects.filter(
        coach=coach,
        client=client,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas suivi par ce coach."})
    goal = ProgressGoal(
        organization=client.organization,
        establishment=establishment,
        client=client,
        coach=coach,
        **fields,
    )
    goal.full_clean()
    goal.save()
    TrainingAuditEvent.objects.create(
        organization=client.organization,
        establishment=establishment,
        actor=actor,
        entity_type="PROGRESS_GOAL",
        entity_id=goal.pk,
        event_type="CREATED",
        new_values={"name": goal.name, "target_value": str(goal.target_value) if goal.target_value is not None else None},
    )
    return goal


@transaction.atomic
def update_progress_goal(*, goal, actor, fields):
    if not has_training_permission(
        actor,
        goal.establishment,
        "manage_training_progress",
    ):
        raise ValidationError({"permission": "Modification d'objectif non autorisée."})
    if actor.pk == goal.coach.user_id and not CoachMemberLink.objects.filter(
        coach=goal.coach,
        client=goal.client,
        establishment=goal.establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"permission": "Le membre n'est plus suivi par ce coach."})
    old = {"current_value": str(goal.current_value) if goal.current_value is not None else None, "status": goal.status}
    for field, value in fields.items():
        setattr(goal, field, value)
    goal.full_clean()
    goal.save()
    TrainingAuditEvent.objects.create(
        organization=goal.organization,
        establishment=goal.establishment,
        actor=actor,
        entity_type="PROGRESS_GOAL",
        entity_id=goal.pk,
        event_type="UPDATED",
        old_values=old,
        new_values={"current_value": str(goal.current_value) if goal.current_value is not None else None, "status": goal.status},
    )
    return goal


def accessible_progress_queryset(user, client, establishment):
    if is_member_account(user, client):
        return ProgressAssessment.objects.filter(client=client, establishment=establishment)
    if not has_training_permission(user, establishment, "view_training_progress"):
        return ProgressAssessment.objects.none()
    if CoachMemberLink.objects.filter(
        coach__user=user,
        client=client,
        establishment=establishment,
        is_active=True,
    ).exists():
        return ProgressAssessment.objects.filter(client=client, establishment=establishment)
    from establishments.models import EstablishmentMembership

    is_coach = EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
        role__name__iexact="coach",
    ).exists()
    if is_coach:
        return ProgressAssessment.objects.none()
    return ProgressAssessment.objects.filter(client=client, establishment=establishment)

