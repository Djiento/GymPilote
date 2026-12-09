from django.core.exceptions import ValidationError
from django.db import transaction

from training.models import (
    CoachMemberLink,
    CoachProfile,
    TrainingAuditEvent,
    WorkoutExerciseLog,
    WorkoutLog,
    WorkoutSetLog,
    WorkoutCorrection,
)
from training.permissions import (
    has_training_permission,
    is_coach_at_establishment,
    is_member_account,
    validate_actor_coach,
)


@transaction.atomic
def create_workout(*, client, establishment, actor, exercises, **fields):
    coach = fields.get("coach")
    member_self = is_member_account(actor, client)
    if member_self:
        if coach is not None or fields.get("coach_comment"):
            raise ValidationError({"coach": "Le membre ne peut pas se faire passer pour un coach."})
    else:
        if not has_training_permission(actor, establishment, "record_workout"):
            raise ValidationError({"permission": "Enregistrement de séance non autorisé."})
        if coach is None and is_coach_at_establishment(actor, establishment):
            coach = CoachProfile.objects.filter(
                user=actor,
                organization=client.organization,
                is_active=True,
                establishment_links__establishment=establishment,
                establishment_links__is_active=True,
            ).first()
            if coach is None:
                raise ValidationError({"coach_id": "Aucun profil coach actif n'est affecté à cette salle."})
            fields["coach"] = coach
        if coach is None or coach.user_id != actor.pk:
            if not has_training_permission(actor, establishment, "manage_training_session"):
                raise ValidationError({"coach_id": "Un coach responsable doit être sélectionné."})
        elif not CoachMemberLink.objects.filter(
            coach=coach,
            client=client,
            establishment=establishment,
            is_active=True,
        ).exists():
            raise ValidationError({"client_id": "Le membre n'est pas suivi par ce coach."})
        if coach is not None and not validate_actor_coach(actor, establishment, coach):
            raise ValidationError({"coach_id": "Un coach ne peut enregistrer qu'en son propre nom."})
        if coach is not None and not coach.establishment_links.filter(
            establishment=establishment,
            is_active=True,
        ).exists():
            raise ValidationError({"coach_id": "Le coach n'intervient pas dans cet établissement."})
    if client.organization_id != establishment.organization_id:
        raise ValidationError({"client_id": "Organisation incohérente."})
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    assignment = fields.get("assignment")
    if assignment and (
        assignment.client_id != client.pk
        or assignment.establishment_id != establishment.pk
    ):
        raise ValidationError({"assignment_id": "Programme attribué à un autre membre."})
    session = fields.get("scheduled_session")
    if session and session.establishment_id != establishment.pk:
        raise ValidationError({"scheduled_session_id": "Séance planifiée dans un autre établissement."})
    log = WorkoutLog(
        organization=client.organization,
        establishment=establishment,
        client=client,
        created_by=actor,
        **fields,
    )
    if member_self and log.status == WorkoutLog.Status.VALIDATED:
        raise ValidationError({"status": "Un membre ne peut pas valider son entraînement."})
    log.full_clean()
    log.save()
    for item_data in exercises:
        sets = item_data.get("sets", [])
        exercise = item_data.get("exercise")
        if exercise is None or exercise.organization_id not in (None, client.organization_id):
            raise ValidationError({"exercises": "Exercice inaccessible dans cette organisation."})
        planned_exercise = item_data.get("planned_exercise")
        if planned_exercise and (
            assignment is None
            or planned_exercise.day.program_id != assignment.snapshot_program_id
        ):
            raise ValidationError({"planned_exercise": "L'exercice ne correspond pas au programme attribué."})
        exercise = WorkoutExerciseLog.objects.create(
            workout=log,
            **{key: value for key, value in item_data.items() if key != "sets"},
        )
        for set_data in sets:
            set_log = WorkoutSetLog(
                workout_exercise=exercise,
                **set_data,
            )
            set_log.full_clean()
            set_log.save()
            WorkoutCorrection.objects.create(
                organization=log.organization,
                establishment=log.establishment,
                workout=log,
                workout_exercise=exercise,
                set_number=set_log.set_number,
                field_name="set",
                old_value={},
                new_value={
                    key: str(value) if value is not None else None
                    for key, value in {
                        "repetitions": set_log.repetitions,
                        "load_kg": set_log.load_kg,
                        "duration_seconds": set_log.duration_seconds,
                        "distance_meters": set_log.distance_meters,
                        "rest_seconds": set_log.rest_seconds,
                    }.items()
                },
                corrected_by=actor,
                reason="Création initiale",
            )
    TrainingAuditEvent.objects.create(
        organization=client.organization,
        establishment=establishment,
        actor=actor,
        entity_type="WORKOUT",
        entity_id=log.pk,
        event_type="CREATED",
        new_values={"status": log.status, "exercise_count": len(exercises)},
    )
    return log


@transaction.atomic
def update_workout(*, workout, actor, fields, exercises=None):
    member_self = is_member_account(actor, workout.client)
    if member_self:
        if set(fields) - {"member_comment", "status"}:
            raise ValidationError({"fields": "Le membre ne peut modifier que son commentaire et son statut."})
        if fields.get("status", workout.status) not in (
            WorkoutLog.Status.DRAFT,
            WorkoutLog.Status.SUBMITTED,
        ):
            raise ValidationError({"status": "Le membre ne peut pas valider l'entraînement."})
    elif not has_training_permission(
        actor,
        workout.establishment,
        "record_workout",
    ):
        raise ValidationError({"permission": "Modification d'entraînement non autorisée."})
    elif workout.coach_id and not validate_actor_coach(
        actor,
        workout.establishment,
        workout.coach,
    ):
        raise ValidationError({"permission": "Vous ne pouvez modifier que vos propres entraînements."})
    elif not is_member_account(actor, workout.client) and not has_training_permission(
        actor, workout.establishment, "manage_training_session"
    ) and not CoachMemberLink.objects.filter(
        coach__user=actor,
        client=workout.client,
        establishment=workout.establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas suivi par ce coach."})
    if workout.status == WorkoutLog.Status.VALIDATED and not member_self:
        raise ValidationError({"status": "Un entraînement validé est en lecture seule."})
    old = {"status": workout.status, "coach_comment": workout.coach_comment, "member_comment": workout.member_comment}
    for field, value in fields.items():
        setattr(workout, field, value)
    if member_self:
        workout.coach_comment = old["coach_comment"]
    workout.full_clean()
    workout.save()
    if exercises is not None:
        if member_self:
            raise ValidationError({"exercises": "Le membre ne peut pas modifier les résultats d'exercices."})
        old_exercises = {
            exercise.position: {
                set.set_number: {
                    "repetitions": set.repetitions,
                    "load_kg": set.load_kg,
                    "duration_seconds": set.duration_seconds,
                    "distance_meters": set.distance_meters,
                    "rest_seconds": set.rest_seconds,
                }
                for set in exercise.sets.all()
            }
            for exercise in workout.exercises.prefetch_related("sets").all()
        }
        workout.exercises.all().delete()
        for item_data in exercises:
            sets = item_data.get("sets", [])
            item_data = dict(item_data)
            exercise = item_data.get("exercise")
            if exercise is None or exercise.organization_id not in (None, workout.organization_id):
                raise ValidationError({"exercises": "Exercice inaccessible dans cette organisation."})
            item = WorkoutExerciseLog.objects.create(
                workout=workout,
                **{key: value for key, value in item_data.items() if key != "sets"},
            )
            for set_data in sets:
                set_log = WorkoutSetLog(workout_exercise=item, **set_data)
                set_log.full_clean()
                set_log.save()
                old_set = old_exercises.get(item.position, {}).get(set_log.set_number)
                new_set = {
                    "repetitions": set_log.repetitions,
                    "load_kg": str(set_log.load_kg) if set_log.load_kg is not None else None,
                    "duration_seconds": set_log.duration_seconds,
                    "distance_meters": str(set_log.distance_meters) if set_log.distance_meters is not None else None,
                    "rest_seconds": set_log.rest_seconds,
                }
                if old_set:
                    old_set = {
                        key: str(value) if value is not None else None
                        for key, value in old_set.items()
                    }
                if old_set != new_set:
                    WorkoutCorrection.objects.create(
                        organization=workout.organization,
                        establishment=workout.establishment,
                        workout=workout,
                        workout_exercise=item,
                        set_number=set_log.set_number,
                        field_name="set",
                        old_value=old_set or {},
                        new_value=new_set,
                        reason="Correction de l'entraînement",
                        corrected_by=actor,
                    )
    TrainingAuditEvent.objects.create(
        organization=workout.organization,
        establishment=workout.establishment,
        actor=actor,
        entity_type="WORKOUT",
        entity_id=workout.pk,
        event_type="UPDATED",
        old_values=old,
        new_values={"status": workout.status, "coach_comment": workout.coach_comment, "member_comment": workout.member_comment},
    )
    return workout

