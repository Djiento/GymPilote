from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from clients.models import Client
from training.models import (
    CoachEstablishment,
    CoachMemberLink,
    Food,
    FoodDiaryEntry,
    FoodDiaryItem,
    MealFood,
    MealFoodAlternative,
    NutritionAssignment,
    NutritionDay,
    NutritionMeal,
    NutritionProgram,
    NutritionReview,
    NutritionWeek,
    TrainingAuditEvent,
)
from training.permissions import (
    has_training_permission,
    is_member_account,
    validate_actor_coach,
)


def _require_permission(actor, establishment, codename):
    if not has_training_permission(actor, establishment, codename):
        raise ValidationError({"permission": "Vous n'êtes pas autorisé à effectuer cette opération."})


def _validate_food_scope(food, program):
    if food.organization_id and food.organization_id != program.organization_id:
        raise ValidationError({"food_id": "Cet aliment appartient à une autre organisation."})
    if food.establishment_id and food.establishment_id != program.establishment_id:
        raise ValidationError({"food_id": "Cet aliment appartient à un autre établissement."})


def _create_nutrition_structure(program, weeks):
    for week_data in weeks:
        week_data = dict(week_data)
        days = week_data.pop("days", [])
        week = NutritionWeek(program=program, **week_data)
        week.full_clean()
        week.save()
        for day_data in days:
            day_data = dict(day_data)
            meals = day_data.pop("meals", [])
            day = NutritionDay(week=week, **day_data)
            day.full_clean()
            day.save()
            for meal_data in meals:
                meal_data = dict(meal_data)
                foods = meal_data.pop("foods", [])
                meal = NutritionMeal(day=day, **meal_data)
                meal.full_clean()
                meal.save()
                for food_data in foods:
                    food_data = dict(food_data)
                    alternatives = food_data.pop("alternatives", [])
                    food_obj = food_data.pop("food", None)
                    food_id = food_data.pop("food_id", None)
                    if food_obj is None and food_id:
                        food_obj = Food.objects.get(pk=food_id)
                    elif food_obj is not None and not isinstance(food_obj, Food):
                        food_obj = Food.objects.get(pk=food_obj)
                    if food_obj:
                        _validate_food_scope(food_obj, program)
                    if not food_data.get("name_snapshot") and food_obj:
                        food_data["name_snapshot"] = food_obj.name
                    meal_food = MealFood(
                        meal=meal,
                        food=food_obj,
                        **food_data,
                    )
                    meal_food.full_clean()
                    meal_food.save()
                    for alternative_data in alternatives:
                        alternative_data = dict(alternative_data)
                        alternative_food = alternative_data.pop("food", None)
                        alternative_food_id = alternative_data.pop("food_id", None)
                        if alternative_food is None and alternative_food_id:
                            alternative_food = Food.objects.get(pk=alternative_food_id)
                        elif alternative_food is not None and not isinstance(alternative_food, Food):
                            alternative_food = Food.objects.get(pk=alternative_food)
                        if alternative_food:
                            _validate_food_scope(alternative_food, program)
                        alternative = MealFoodAlternative(
                            meal_food=meal_food,
                            food=alternative_food,
                            **alternative_data,
                        )
                        alternative.full_clean()
                        alternative.save()


def _serialize_structure(program):
    weeks = []
    for week in program.weeks.prefetch_related("days__meals__foods__alternatives").all():
        days = []
        for day in week.days.all():
            meals = []
            for meal in day.meals.all():
                foods = []
                for food in meal.foods.all():
                    foods.append(
                        {
                            "food_id": str(food.food_id) if food.food_id else None,
                            "name_snapshot": food.name_snapshot,
                            "quantity": str(food.quantity),
                            "unit": food.unit,
                            "calories_kcal": str(food.calories_kcal) if food.calories_kcal is not None else None,
                            "protein_g": str(food.protein_g) if food.protein_g is not None else None,
                            "carbohydrates_g": str(food.carbohydrates_g) if food.carbohydrates_g is not None else None,
                            "fat_g": str(food.fat_g) if food.fat_g is not None else None,
                            "fiber_g": str(food.fiber_g) if food.fiber_g is not None else None,
                            "comments": food.comments,
                            "position": food.position,
                            "alternatives": [
                                {
                                    "food_id": str(item.food_id) if item.food_id else None,
                                    "name": item.name,
                                    "quantity": str(item.quantity) if item.quantity is not None else None,
                                    "unit": item.unit,
                                    "instructions": item.instructions,
                                }
                                for item in food.alternatives.all()
                            ],
                        }
                    )
                meals.append(
                    {
                        "kind": meal.kind,
                        "name": meal.name,
                        "recommended_time": meal.recommended_time.isoformat() if meal.recommended_time else None,
                        "description": meal.description,
                        "instructions": meal.instructions,
                        "comments": meal.comments,
                        "position": meal.position,
                        "foods": foods,
                    }
                )
            days.append(
                {
                    "day_number": day.day_number,
                    "title": day.title,
                    "notes": day.notes,
                    "meals": meals,
                }
            )
        weeks.append(
            {"week_number": week.week_number, "title": week.title, "notes": week.notes, "days": days}
        )
    return weeks


@transaction.atomic
def create_nutrition_program(*, actor, establishment, coach, weeks, **fields):
    _require_permission(actor, establishment, "manage_nutrition_program")
    if not coach.is_active or coach.organization_id != establishment.organization_id:
        raise ValidationError({"coach_id": "Coach inactif ou organisation incohérente."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'intervient pas dans cet établissement."})
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut créer que ses propres programmes."})
    fields["professional_qualified"] = coach.is_nutrition_professional
    program = NutritionProgram(
        organization=establishment.organization,
        establishment=establishment,
        coach=coach,
        **fields,
    )
    program.full_clean()
    program.save()
    _create_nutrition_structure(program, weeks)
    if program.status == NutritionProgram.Status.ACTIVE and not program.weeks.filter(
        days__meals__isnull=False
    ).exists():
        raise ValidationError({"weeks": "Un programme actif doit contenir au moins un repas."})
    TrainingAuditEvent.objects.create(
        organization=establishment.organization,
        establishment=establishment,
        actor=actor,
        entity_type="NUTRITION_PROGRAM",
        entity_id=program.pk,
        event_type="CREATED",
        new_values={"name": program.name, "status": program.status},
    )
    return program


@transaction.atomic
def duplicate_nutrition_program(*, program, actor, name=None):
    _require_permission(actor, program.establishment, "manage_nutrition_program")
    if not validate_actor_coach(actor, program.establishment, program.coach):
        raise ValidationError({"permission": "Vous ne pouvez dupliquer que vos propres programmes."})
    if not program.is_template or program.member_id:
        raise ValidationError({"program": "Seul un modèle peut être dupliqué."})
    clone = NutritionProgram.objects.create(
        organization=program.organization,
        establishment=program.establishment,
        coach=program.coach,
        name=name or f"{program.name} (copie)",
        description=program.description,
        goal=program.goal,
        custom_goal=program.custom_goal,
        duration=program.duration,
        custom_duration_days=program.custom_duration_days,
        status=NutritionProgram.Status.DRAFT,
        is_template=True,
        general_recommendations=program.general_recommendations,
        professional_qualified=program.professional_qualified,
        source_program=program,
        version=1,
    )
    _create_nutrition_structure(clone, _serialize_structure(program))
    TrainingAuditEvent.objects.create(
        organization=program.organization,
        establishment=program.establishment,
        actor=actor,
        entity_type="NUTRITION_PROGRAM",
        entity_id=clone.pk,
        event_type="DUPLICATED",
        new_values={"source_program_id": str(program.pk)},
    )
    return clone


@transaction.atomic
def assign_nutrition_program(
    *,
    program,
    member,
    coach,
    actor,
    starts_on=None,
    ends_on=None,
    individual_goal="",
    observations="",
):
    establishment = program.establishment
    _require_permission(actor, establishment, "assign_nutrition_program")
    if not program.is_template or program.status != NutritionProgram.Status.ACTIVE:
        raise ValidationError({"program_id": "Seul un modèle nutritionnel actif peut être attribué."})
    if member.status != Client.Status.ACTIVE:
        raise ValidationError({"member_id": "Seul un membre actif peut recevoir un programme nutritionnel."})
    if not program.weeks.filter(days__meals__isnull=False).exists():
        raise ValidationError({"program_id": "Le programme ne contient aucun repas."})
    if member.organization_id != program.organization_id:
        raise ValidationError({"member_id": "Le membre et le programme appartiennent à des organisations différentes."})
    if not member.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"member_id": "Le membre n'est pas rattaché à cet établissement."})
    if coach.organization_id != program.organization_id or not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'est pas autorisé dans cet établissement."})
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut attribuer qu'en son propre nom."})
    starts_on = starts_on or timezone.localdate()
    if ends_on and ends_on < starts_on:
        raise ValidationError({"ends_on": "La fin doit suivre le début."})

    snapshot = NutritionProgram.objects.create(
        organization=program.organization,
        establishment=establishment,
        coach=coach,
        member=member,
        name=program.name,
        description=program.description,
        goal=program.goal,
        custom_goal=program.custom_goal,
        duration=program.duration,
        custom_duration_days=program.custom_duration_days,
        starts_on=starts_on,
        ends_on=ends_on,
        status=NutritionProgram.Status.ACTIVE,
        is_template=False,
        general_recommendations=program.general_recommendations,
        professional_qualified=coach.is_nutrition_professional,
        source_program=program,
        snapshot_for_member=member,
        version=program.version,
    )
    _create_nutrition_structure(snapshot, _serialize_structure(program))
    assignment = NutritionAssignment(
        organization=program.organization,
        establishment=establishment,
        member=member,
        coach=coach,
        source_program=program,
        snapshot_program=snapshot,
        starts_on=starts_on,
        ends_on=ends_on,
        individual_goal=individual_goal.strip(),
        observations=observations.strip(),
        status=NutritionAssignment.Status.ACTIVE,
    )
    assignment.full_clean()
    assignment.save()
    CoachMemberLink.objects.update_or_create(
        coach=coach,
        client=member,
        establishment=establishment,
        defaults={"is_active": True},
    )
    TrainingAuditEvent.objects.create(
        organization=program.organization,
        establishment=establishment,
        actor=actor,
        entity_type="NUTRITION_ASSIGNMENT",
        entity_id=assignment.pk,
        event_type="ASSIGNED",
        new_values={
            "member_id": str(member.pk),
            "source_program_id": str(program.pk),
            "snapshot_program_id": str(snapshot.pk),
        },
    )
    return assignment


def _can_manage_member_data(actor, member, establishment, *, allow_self=True):
    if allow_self and is_member_account(actor, member):
        return "member"
    if has_training_permission(actor, establishment, "manage_food_diary"):
        linked_coach = CoachMemberLink.objects.filter(
            client=member,
            establishment=establishment,
            coach__user=actor,
            coach__is_active=True,
            is_active=True,
        ).exists()
        if linked_coach:
            return "coach"
        if CoachEstablishment.objects.filter(
            coach__user=actor,
            coach__is_active=True,
            establishment=establishment,
            is_active=True,
        ).exists():
            raise ValidationError({"permission": "Le coach n'est pas affecté à ce membre."})
        return "manager"
    raise ValidationError({"permission": "Accès au journal nutritionnel non autorisé."})


@transaction.atomic
def create_food_diary_entry(
    *,
    member,
    establishment,
    actor,
    items=None,
    **fields,
):
    if member.organization_id != establishment.organization_id:
        raise ValidationError({"member_id": "Organisation incohérente."})
    if not member.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"member_id": "Le membre n'est pas rattaché à cet établissement."})
    actor_kind = _can_manage_member_data(actor, member, establishment)
    assignment = fields.get("assignment")
    if assignment:
        if (
            assignment.member_id != member.pk
            or assignment.establishment_id != establishment.pk
        ):
            raise ValidationError({"assignment_id": "Ce programme n'appartient pas à ce membre."})
        if assignment.status != NutritionAssignment.Status.ACTIVE:
            raise ValidationError({"assignment_id": "Seul un programme nutritionnel actif accepte un journal."})
    planned_meal = fields.get("planned_meal")
    if planned_meal and not assignment:
        raise ValidationError({"planned_meal_id": "Un repas prévu exige un programme attribué."})
    if actor_kind == "member" and fields.get("coach_observation"):
        raise ValidationError({"coach_observation": "Le membre ne peut pas modifier l'observation du coach."})
    entry = FoodDiaryEntry(
        organization=member.organization,
        establishment=establishment,
        member=member,
        recorded_by=actor,
        **fields,
    )
    entry.full_clean()
    entry.save()
    for item_data in items or []:
        food = item_data.get("food")
        if food:
            if food.organization_id and food.organization_id != member.organization_id:
                raise ValidationError({"food_id": "Aliment non accessible dans cette organisation."})
            if food.establishment_id and food.establishment_id != establishment.pk:
                raise ValidationError({"food_id": "Aliment non accessible dans cet établissement."})
        item = FoodDiaryItem(entry=entry, **item_data)
        item.full_clean()
        item.save()
    TrainingAuditEvent.objects.create(
        organization=member.organization,
        establishment=establishment,
        actor=actor,
        entity_type="FOOD_DIARY",
        entity_id=entry.pk,
        event_type="CREATED",
        new_values={"status": entry.status, "meal_date": entry.meal_date.isoformat()},
    )
    return entry


@transaction.atomic
def update_food_diary_entry(*, entry, actor, fields, items=None):
    actor_kind = _can_manage_member_data(
        actor,
        entry.member,
        entry.establishment,
    )
    if actor_kind == "member" and "coach_observation" in fields:
        raise ValidationError({"coach_observation": "Le membre ne peut pas modifier l'observation du coach."})
    assignment = fields.get("assignment", entry.assignment)
    planned_meal = fields.get("planned_meal", entry.planned_meal)
    if assignment and (
        assignment.member_id != entry.member_id
        or assignment.establishment_id != entry.establishment_id
    ):
        raise ValidationError({"assignment": "Le programme ne concerne pas ce membre."})
    if planned_meal and (
        not assignment
        or planned_meal.day.week.program_id != assignment.snapshot_program_id
    ):
        raise ValidationError({"planned_meal": "Ce repas n'appartient pas au programme attribué."})
    old_items = list(entry.items.order_by("id").values(
        "food_id", "name", "actual_quantity", "unit", "comment"
    )) if items is not None else None
    old = {"status": entry.status, "member_comment": entry.member_comment}
    if old_items is not None:
        old["items"] = [
            {**item, "actual_quantity": str(item["actual_quantity"]) if item["actual_quantity"] is not None else None}
            for item in old_items
        ]
    for field, value in fields.items():
        setattr(entry, field, value)
    entry.full_clean()
    entry.save()
    if items is not None:
        new_items = []
        entry.items.all().delete()
        for item_data in items:
            item_data = dict(item_data)
            food = item_data.get("food")
            if food and (
                (food.organization_id and food.organization_id != entry.organization_id)
                or (food.establishment_id and food.establishment_id != entry.establishment_id)
            ):
                raise ValidationError({"food": "Aliment inaccessible dans cet établissement."})
            item = FoodDiaryItem(entry=entry, **item_data)
            item.full_clean()
            item.save()
            new_items.append({
                "food_id": str(item.food_id) if item.food_id else None,
                "name": item.name,
                "actual_quantity": str(item.actual_quantity) if item.actual_quantity is not None else None,
                "unit": item.unit,
                "comment": item.comment,
            })
    else:
        new_items = None
    TrainingAuditEvent.objects.create(
        organization=entry.organization,
        establishment=entry.establishment,
        actor=actor,
        entity_type="FOOD_DIARY",
        entity_id=entry.pk,
        event_type="UPDATED",
        old_values=old,
        new_values={
            "status": entry.status,
            "member_comment": entry.member_comment,
            **({"items": new_items} if new_items is not None else {}),
        },
    )
    return entry


def nutrition_adherence(assignment, *, start_date=None, end_date=None):
    start_date = max(start_date or assignment.starts_on, assignment.starts_on)
    end_date = min(
        end_date or assignment.ends_on or timezone.localdate(),
        assignment.ends_on or end_date or timezone.localdate(),
    )
    if end_date < start_date:
        return {
            "planned_meals": 0,
            "completed": 0,
            "partially_completed": 0,
            "skipped": 0,
            "not_reported": 0,
            "tracking_rate": 0,
            "adherence_rate": None,
        }
    meals_by_day = {}
    for week in assignment.snapshot_program.weeks.prefetch_related("days__meals").all():
        for day in week.days.all():
            offset = (week.week_number - 1) * 7 + day.day_number - 1
            planned_day = assignment.starts_on + timedelta(days=offset)
            if start_date <= planned_day <= end_date:
                meals_by_day[planned_day] = list(day.meals.all())
    planned_meal_ids = {
        meal.pk
        for meals in meals_by_day.values()
        for meal in meals
    }
    entries = FoodDiaryEntry.objects.filter(
        assignment=assignment,
        meal_date__gte=start_date,
        meal_date__lte=end_date,
        planned_meal_id__in=planned_meal_ids,
    )
    reported_by_meal = {}
    for entry in entries.order_by("-updated_at"):
        reported_by_meal.setdefault(entry.planned_meal_id, entry.status)
    counts = {
        "planned_meals": 0,
        "completed": 0,
        "partially_completed": 0,
        "skipped": 0,
        "not_reported": 0,
    }
    for day, meals in meals_by_day.items():
        for meal in meals:
            counts["planned_meals"] += 1
            state = reported_by_meal.get(meal.pk)
            if state == FoodDiaryEntry.Status.COMPLETED:
                counts["completed"] += 1
            elif state == FoodDiaryEntry.Status.PARTIALLY_COMPLETED:
                counts["partially_completed"] += 1
            elif state == FoodDiaryEntry.Status.SKIPPED:
                counts["skipped"] += 1
            else:
                counts["not_reported"] += 1
    tracked = counts["completed"] + counts["partially_completed"] + counts["skipped"]
    counts["tracking_rate"] = tracked / counts["planned_meals"] if counts["planned_meals"] else 0
    counts["adherence_rate"] = (
        (counts["completed"] + counts["partially_completed"] * 0.5) / tracked
        if tracked
        else None
    )
    return counts


@transaction.atomic
def create_nutrition_review(
    *,
    assignment,
    actor,
    period,
    period_start,
    period_end,
    member_comment="",
    coach_observation="",
):
    _require_permission(actor, assignment.establishment, "manage_nutrition_review")
    coach = assignment.coach
    if not validate_actor_coach(actor, assignment.establishment, coach):
        raise ValidationError({"permission": "Vous ne pouvez rédiger que vos propres bilans."})
    if coach.user_id != actor.pk and not has_training_permission(
        actor,
        assignment.establishment,
        "manage_nutrition_review",
    ):
        raise ValidationError({"permission": "Vous n'êtes pas autorisé à rédiger ce bilan."})
    summary = nutrition_adherence(
        assignment,
        start_date=period_start,
        end_date=period_end,
    )
    review = NutritionReview.objects.create(
        assignment=assignment,
        coach=coach,
        period=period,
        period_start=period_start,
        period_end=period_end,
        completed_meals=summary["completed"],
        partial_meals=summary["partially_completed"],
        skipped_meals=summary["skipped"],
        member_comment=member_comment.strip(),
        coach_observation=coach_observation.strip(),
    )
    TrainingAuditEvent.objects.create(
        organization=assignment.organization,
        establishment=assignment.establishment,
        actor=actor,
        entity_type="NUTRITION_REVIEW",
        entity_id=review.pk,
        event_type="CREATED",
        new_values=summary,
    )
    return review


def nutrition_progress_for_member(member, establishment):
    assignments = NutritionAssignment.objects.filter(
        member=member,
        establishment=establishment,
    ).select_related("coach__user", "snapshot_program")
    return {
        "assignments": list(assignments),
        "diary": FoodDiaryEntry.objects.filter(
            member=member,
            establishment=establishment,
        ).prefetch_related("items__food", "planned_meal"),
        "reviews": NutritionReview.objects.filter(
            assignment__in=assignments,
        ).select_related("coach__user"),
    }


@transaction.atomic
def update_nutrition_program(*, program, actor, fields, weeks=None):
    _require_permission(actor, program.establishment, "manage_nutrition_program")
    if not validate_actor_coach(actor, program.establishment, program.coach):
        raise ValidationError({"permission": "Vous ne pouvez modifier que vos propres programmes."})
    if not program.is_template or program.member_id:
        raise ValidationError({"program": "Un programme attribué figé ne peut pas être modifié."})
    old_values = {"name": program.name, "status": program.status, "version": program.version}
    for field, value in fields.items():
        if field == "professional_qualified":
            continue
        setattr(program, field, value)
    if program.goal == NutritionProgram.Goal.CUSTOM and not program.custom_goal.strip():
        raise ValidationError({"custom_goal": "Un objectif personnalisé est requis."})
    program.version += 1
    program.full_clean()
    program.save()
    if weeks is not None:
        program.weeks.all().delete()
        _create_nutrition_structure(program, weeks)
    TrainingAuditEvent.objects.create(
        organization=program.organization,
        establishment=program.establishment,
        actor=actor,
        entity_type="NUTRITION_PROGRAM",
        entity_id=program.pk,
        event_type="UPDATED",
        old_values=old_values,
        new_values={"name": program.name, "status": program.status, "version": program.version},
    )
    return program


@transaction.atomic
def transition_nutrition_assignment(*, assignment, actor, target_status):
    _require_permission(actor, assignment.establishment, "assign_nutrition_program")
    allowed = {
        NutritionAssignment.Status.ACTIVE: {
            NutritionAssignment.Status.PAUSED,
            NutritionAssignment.Status.COMPLETED,
            NutritionAssignment.Status.CANCELLED,
            NutritionAssignment.Status.ARCHIVED,
        },
        NutritionAssignment.Status.PAUSED: {
            NutritionAssignment.Status.ACTIVE,
            NutritionAssignment.Status.CANCELLED,
            NutritionAssignment.Status.COMPLETED,
            NutritionAssignment.Status.ARCHIVED,
        },
        NutritionAssignment.Status.COMPLETED: {
            NutritionAssignment.Status.ARCHIVED,
        },
        NutritionAssignment.Status.CANCELLED: {
            NutritionAssignment.Status.ARCHIVED,
        },
    }
    if target_status not in allowed.get(assignment.status, set()):
        raise ValidationError({"status": "Transition de statut nutritionnel non autorisée."})
    old_status = assignment.status
    assignment.status = target_status
    assignment.save(update_fields=["status", "updated_at"])
    snapshot = assignment.snapshot_program
    snapshot_status = {
        NutritionAssignment.Status.ACTIVE: NutritionProgram.Status.ACTIVE,
        NutritionAssignment.Status.PAUSED: NutritionProgram.Status.PAUSED,
        NutritionAssignment.Status.COMPLETED: NutritionProgram.Status.COMPLETED,
        NutritionAssignment.Status.CANCELLED: NutritionProgram.Status.CANCELLED,
        NutritionAssignment.Status.ARCHIVED: NutritionProgram.Status.ARCHIVED,
    }[target_status]
    snapshot.status = snapshot_status
    snapshot.save(update_fields=["status", "updated_at"])
    TrainingAuditEvent.objects.create(
        organization=assignment.organization,
        establishment=assignment.establishment,
        actor=actor,
        entity_type="NUTRITION_ASSIGNMENT",
        entity_id=assignment.pk,
        event_type=target_status,
        old_values={"status": old_status},
        new_values={"status": target_status},
    )
    return assignment
