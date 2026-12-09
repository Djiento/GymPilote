from copy import deepcopy
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from clients.models import Client
from establishments.models import Establishment

from training.models import (
    CoachEstablishment,
    CoachMemberLink,
    Exercise,
    ProgressGoal,
    TrainingAssignment,
    TrainingAssignmentEvent,
    TrainingAuditEvent,
    TrainingProgram,
    TrainingProgramDay,
    TrainingProgramExercise,
)
from training.permissions import has_training_permission, validate_actor_coach


PROGRAM_DAY_FIELDS = ("week_number", "day_number", "title", "notes")
PROGRAM_EXERCISE_FIELDS = (
    "exercise_id",
    "position",
    "sets",
    "repetitions",
    "target_load_kg",
    "duration_seconds",
    "distance_meters",
    "rest_seconds",
    "instructions",
)


def _require_permission(actor, establishment, codename):
    if not has_training_permission(actor, establishment, codename):
        raise ValidationError({"permission": "Vous n'êtes pas autorisé à effectuer cette opération."})


def _validate_coach(coach, establishment):
    if not coach.is_active or coach.organization_id != establishment.organization_id:
        raise ValidationError({"coach_id": "Coach inactif ou appartenant à une autre organisation."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'est pas affecté à cet établissement."})


def _audit(*, establishment, actor, entity_type, entity_id, event_type, old=None, new=None, reason=""):
    return TrainingAuditEvent.objects.create(
        organization=establishment.organization,
        establishment=establishment,
        actor=actor,
        entity_type=entity_type,
        entity_id=entity_id,
        event_type=event_type,
        old_values=old or {},
        new_values=new or {},
        reason=reason,
    )


@transaction.atomic
def create_training_program(*, actor, establishment, coach, days, **fields):
    _require_permission(actor, establishment, "manage_training_program")
    _validate_coach(coach, establishment)
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut créer que ses propres programmes."})
    program = TrainingProgram(
        organization=establishment.organization,
        establishment=establishment,
        coach=coach,
        **fields,
    )
    program.full_clean()
    program.save()
    _replace_training_days(program, days)
    if program.status == TrainingProgram.Status.PUBLISHED and not program.days.filter(
        exercises__isnull=False
    ).exists():
        raise ValidationError({"days": "Un programme publié doit contenir au moins un exercice."})
    _audit(
        establishment=establishment,
        actor=actor,
        entity_type="TRAINING_PROGRAM",
        entity_id=program.pk,
        event_type="CREATED",
        new={"name": program.name, "status": program.status},
    )
    return program


def _replace_training_days(program, days):
    program.days.all().delete()
    for day_data in days:
        exercises = day_data.get("exercises", [])
        day = TrainingProgramDay.objects.create(
            program=program,
            **{field: day_data[field] for field in PROGRAM_DAY_FIELDS if field in day_data},
        )
        for exercise_data in exercises:
            data = {
                field: exercise_data[field]
                for field in PROGRAM_EXERCISE_FIELDS
                if field in exercise_data
            }
            exercise = Exercise.objects.get(pk=data.pop("exercise_id"))
            item = TrainingProgramExercise(
                day=day,
                exercise=exercise,
                **data,
            )
            item.full_clean()
            item.save()


@transaction.atomic
def update_training_program(*, program, actor, fields, days=None):
    _require_permission(actor, program.establishment, "manage_training_program")
    if not validate_actor_coach(actor, program.establishment, program.coach):
        raise ValidationError({"permission": "Vous ne pouvez modifier que vos propres programmes."})
    if program.snapshot_for_client_id:
        raise ValidationError({"program": "Un programme attribué figé ne peut pas être modifié."})
    old_values = {"name": program.name, "status": program.status, "version": program.version}
    for field, value in fields.items():
        setattr(program, field, value)
    program.version += 1
    program.full_clean()
    program.save()
    if days is not None:
        _replace_training_days(program, days)
    if program.status == TrainingProgram.Status.PUBLISHED and not program.days.filter(
        exercises__isnull=False
    ).exists():
        raise ValidationError({"days": "Un programme publié doit contenir au moins un exercice."})
    _audit(
        establishment=program.establishment,
        actor=actor,
        entity_type="TRAINING_PROGRAM",
        entity_id=program.pk,
        event_type="UPDATED",
        old=old_values,
        new={"name": program.name, "status": program.status, "version": program.version},
    )
    return program


def _clone_training_program(source, *, client=None, name=None, status=None):
    snapshot = TrainingProgram.objects.create(
        organization=source.organization,
        establishment=source.establishment,
        coach=source.coach,
        name=name or source.name,
        description=source.description,
        goal=source.goal,
        custom_goal=source.custom_goal,
        level=source.level,
        duration_weeks=source.duration_weeks,
        status=status or source.Status.DRAFT,
        source_program=source,
        snapshot_for_client=client,
        version=1,
    )
    for day in source.days.prefetch_related("exercises__exercise").all():
        cloned_day = TrainingProgramDay.objects.create(
            program=snapshot,
            week_number=day.week_number,
            day_number=day.day_number,
            title=day.title,
            notes=day.notes,
        )
        for item in day.exercises.all():
            TrainingProgramExercise.objects.create(
                day=cloned_day,
                exercise=item.exercise,
                position=item.position,
                sets=item.sets,
                repetitions=item.repetitions,
                target_load_kg=item.target_load_kg,
                duration_seconds=item.duration_seconds,
                distance_meters=item.distance_meters,
                rest_seconds=item.rest_seconds,
                instructions=item.instructions,
                snapshot_name=item.exercise.name,
                snapshot_description=item.exercise.description,
                snapshot_primary_muscle_group=item.exercise.primary_muscle_group,
                snapshot_exercise_type=item.exercise.exercise_type,
                snapshot_difficulty=item.exercise.difficulty,
                snapshot_equipment=item.exercise.equipment,
                snapshot_instructions=item.exercise.instructions,
                snapshot_safety_tips=item.exercise.safety_tips,
            )
    return snapshot


@transaction.atomic
def duplicate_training_program(*, program, actor, name=None):
    _require_permission(actor, program.establishment, "manage_training_program")
    if not validate_actor_coach(actor, program.establishment, program.coach):
        raise ValidationError({"permission": "Vous ne pouvez dupliquer que vos propres programmes."})
    if program.snapshot_for_client_id:
        raise ValidationError({"program": "Un snapshot attribué ne peut pas être dupliqué comme modèle."})
    clone = _clone_training_program(program, name=name, status=TrainingProgram.Status.DRAFT)
    clone.snapshot_for_client = None
    clone.save(update_fields=["snapshot_for_client"])
    _audit(
        establishment=program.establishment,
        actor=actor,
        entity_type="TRAINING_PROGRAM",
        entity_id=clone.pk,
        event_type="DUPLICATED",
        new={"source_program_id": str(program.pk)},
    )
    return clone


@transaction.atomic
def assign_training_program(
    *,
    program,
    client,
    coach,
    actor,
    start_date=None,
    planned_end_date=None,
    individual_goal="",
    comments="",
    status=TrainingAssignment.Status.ACTIVE,
):
    establishment = program.establishment
    _require_permission(actor, establishment, "assign_training_program")
    _validate_coach(coach, establishment)
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut attribuer un programme qu'en son propre nom."})
    if program.snapshot_for_client_id or program.status != TrainingProgram.Status.PUBLISHED:
        raise ValidationError({"program_id": "Seul un programme modèle publié peut être attribué."})
    if client.status != Client.Status.ACTIVE:
        raise ValidationError({"client_id": "Seul un membre actif peut recevoir un programme."})
    if not program.days.filter(exercises__isnull=False).exists():
        raise ValidationError({"program_id": "Le programme ne contient aucun exercice."})
    if program.organization_id != client.organization_id:
        raise ValidationError({"client_id": "Le membre et le programme appartiennent à des organisations différentes."})
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    if status not in TrainingAssignment.Status.values:
        raise ValidationError({"status": "Statut d'affectation invalide."})
    effective_start = start_date or timezone.localdate()
    if planned_end_date and planned_end_date < effective_start:
        raise ValidationError({"planned_end_date": "La fin prévue doit suivre le début."})
    snapshot = _clone_training_program(
        program,
        client=client,
        status=TrainingProgram.Status.PUBLISHED,
    )
    assignment = TrainingAssignment(
        organization=program.organization,
        establishment=establishment,
        client=client,
        coach=coach,
        source_program=program,
        snapshot_program=snapshot,
        start_date=effective_start,
        planned_end_date=planned_end_date,
        individual_goal=individual_goal.strip(),
        comments=comments.strip(),
        status=status,
    )
    assignment.full_clean()
    assignment.save()
    CoachMemberLink.objects.update_or_create(
        coach=coach,
        client=client,
        establishment=establishment,
        defaults={"is_active": True},
    )
    TrainingAssignmentEvent.objects.create(
        assignment=assignment,
        actor=actor,
        event_type="ASSIGNED",
        new_values={
            "status": assignment.status,
            "start_date": assignment.start_date.isoformat(),
            "source_program_id": str(program.pk),
            "snapshot_program_id": str(snapshot.pk),
        },
    )
    _audit(
        establishment=establishment,
        actor=actor,
        entity_type="TRAINING_ASSIGNMENT",
        entity_id=assignment.pk,
        event_type="ASSIGNED",
        new={"member_id": str(client.pk), "program_id": str(program.pk)},
    )
    return assignment


@transaction.atomic
def transition_training_assignment(*, assignment, actor, target_status, reason=""):
    _require_permission(actor, assignment.establishment, "assign_training_program")
    allowed = {
        TrainingAssignment.Status.ACTIVE: {
            TrainingAssignment.Status.PAUSED,
            TrainingAssignment.Status.COMPLETED,
            TrainingAssignment.Status.CANCELLED,
        },
        TrainingAssignment.Status.PAUSED: {
            TrainingAssignment.Status.ACTIVE,
            TrainingAssignment.Status.CANCELLED,
        },
        TrainingAssignment.Status.DRAFT: {
            TrainingAssignment.Status.ACTIVE,
            TrainingAssignment.Status.CANCELLED,
        },
    }
    if target_status not in allowed.get(assignment.status, set()):
        raise ValidationError({"status": "Transition de statut non autorisée."})
    old_status = assignment.status
    assignment.status = target_status
    assignment.save(update_fields=["status", "updated_at"])
    TrainingAssignmentEvent.objects.create(
        assignment=assignment,
        actor=actor,
        event_type=target_status,
        old_values={"status": old_status},
        new_values={"status": target_status},
        reason=reason.strip(),
    )
    _audit(
        establishment=assignment.establishment,
        actor=actor,
        entity_type="TRAINING_ASSIGNMENT",
        entity_id=assignment.pk,
        event_type=target_status,
        old={"status": old_status},
        new={"status": target_status},
        reason=reason,
    )
    return assignment

