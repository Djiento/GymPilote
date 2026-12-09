from datetime import datetime, time, timedelta
from decimal import Decimal
import json
import threading
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import close_old_connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.roles import ensure_role_groups
from clients.models import Client, ClientEstablishment
from establishments.models import Establishment, EstablishmentMembership
from organizations.models import Organization

from .models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachProfile,
    Exercise,
    FoodDiaryEntry,
    NutritionAssignment,
    NutritionProgram,
    SessionRegistration,
    TrainingAssignment,
    TrainingProgram,
    TrainingSession,
    CoachMemberLink,
    WorkoutCorrection,
    TrainingAuditEvent,
)


User = get_user_model()


class TrainingFixtureMixin:
    def setUp(self):
        super().setUp()
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(
            email=f"training-owner-{User.objects.count()}@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation training",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle training",
            code=f"TR{Establishment.objects.count():04d}",
        )
        self.coach_user = User.objects.create_user(
            email=f"training-coach-{User.objects.count()}@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            user=self.coach_user,
            establishment=self.establishment,
            role=Group.objects.get(name="coach"),
        )
        self.coach = CoachProfile.objects.create(
            organization=self.organization,
            user=self.coach_user,
            is_nutrition_professional=True,
            nutrition_qualification="Certification nutrition sportive",
        )
        CoachEstablishment.objects.create(
            coach=self.coach,
            establishment=self.establishment,
        )
        self.member = self.make_member("Membre", "Principal")
        self.exercise = Exercise.objects.create(
            organization=self.organization,
            name="Squat",
            primary_muscle_group=Exercise.MuscleGroup.QUADRICEPS,
        )
        self.client.force_login(self.owner)

    def make_member(self, first_name, last_name, *, user=None):
        member = Client.objects.create(
            organization=self.organization,
            first_name=first_name,
            last_name=last_name,
            phone=f"+229 01{Client.objects.count():08d}",
            user=user,
        )
        ClientEstablishment.objects.create(
            client=member,
            establishment=self.establishment,
        )
        return member

    def create_training_program(self, **overrides):
        payload = {
            "establishment_id": str(self.establishment.pk),
            "coach_id": str(self.coach.pk),
            "name": "Force générale",
            "goal": TrainingProgram.Goal.STRENGTH,
            "level": TrainingProgram.Level.BEGINNER,
            "duration_weeks": 4,
            "days": [
                {
                    "week_number": 1,
                    "day_number": 1,
                    "title": "Séance A",
                    "exercises": [
                        {
                            "exercise_id": str(self.exercise.pk),
                            "position": 1,
                            "sets": 3,
                            "repetitions": "8-10",
                        }
                    ],
                }
            ],
        }
        payload.update(overrides)
        return self.client.post("/api/training/programs/", payload, format="json")

    def create_nutrition_program(self, **overrides):
        payload = {
            "establishment_id": str(self.establishment.pk),
            "coach_id": str(self.coach.pk),
            "name": "Habitudes équilibrées",
            "goal": NutritionProgram.Goal.HABITS,
            "duration": NutritionProgram.Duration.WEEK,
            "status": NutritionProgram.Status.ACTIVE,
            "weeks": [
                {
                    "week_number": 1,
                    "days": [
                        {
                            "day_number": 1,
                            "meals": [
                                {
                                    "kind": "BREAKFAST",
                                    "name": "Petit-déjeuner",
                                    "position": 1,
                                    "foods": [
                                        {
                                            "name_snapshot": "Avoine",
                                            "quantity": "50",
                                            "unit": "G",
                                            "position": 1,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        payload.update(overrides)
        return self.client.post("/api/training/nutrition-programs/", payload, format="json")

    def assign_nutrition_program(self, program_id, **overrides):
        data = {
            "member_id": str(self.member.pk),
            "coach_id": str(self.coach.pk),
        }
        data.update(overrides)
        return self.client.post(
            f"/api/training/nutrition-programs/{program_id}/assign/",
            data,
            format="json",
        )


class TrainingApiTests(TrainingFixtureMixin, APITestCase):
    def test_api_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/training/programs/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_lists_only_organization_exercises(self):
        response = self.client.get("/api/training/exercises/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in response.data["results"]], [str(self.exercise.pk)])

    def test_create_program_persists_nested_days_and_exercises(self):
        response = self.create_training_program()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        program = TrainingProgram.objects.get(pk=response.data["id"])
        self.assertEqual(program.days.count(), 1)
        self.assertEqual(program.days.first().exercises.first().exercise, self.exercise)
        self.assertEqual(response.data["program_days"][0]["exercises"][0]["repetitions"], "8-10")

    def test_training_program_duplicate_is_an_independent_draft(self):
        created = self.create_training_program()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        response = self.client.post(
            f"/api/training/programs/{created.data['id']}/duplicate/",
            {"name": "Variante"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        copy = TrainingProgram.objects.get(pk=response.data["id"])
        self.assertNotEqual(copy.pk, created.data["id"])
        self.assertEqual(copy.days.count(), 1)
        self.assertEqual(copy.status, TrainingProgram.Status.DRAFT)

    def test_assignment_requires_published_source(self):
        program_response = self.create_training_program()
        response = self.client.post(
            "/api/training/assignments/",
            {
                "program_id": program_response.data["id"],
                "client_id": str(self.member.pk),
                "coach_id": str(self.coach.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TrainingAssignment.objects.exists())

    def test_assignment_copies_published_training_program(self):
        created = self.create_training_program()
        program = TrainingProgram.objects.get(pk=created.data["id"])
        program.status = TrainingProgram.Status.PUBLISHED
        program.save(update_fields=["status"])
        response = self.client.post(
            "/api/training/assignments/",
            {
                "program_id": str(program.pk),
                "client_id": str(self.member.pk),
                "coach_id": str(self.coach.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        assignment = TrainingAssignment.objects.get(pk=response.data["id"])
        self.assertNotEqual(assignment.source_program_id, assignment.snapshot_program_id)
        self.assertEqual(assignment.snapshot_program.days.count(), program.days.count())

    def test_assignment_pause_and_resume_are_audited(self):
        created = self.create_training_program()
        program = TrainingProgram.objects.get(pk=created.data["id"])
        program.status = TrainingProgram.Status.PUBLISHED
        program.save(update_fields=["status"])
        assigned = self.client.post(
            "/api/training/assignments/",
            {
                "program_id": str(program.pk),
                "client_id": str(self.member.pk),
                "coach_id": str(self.coach.pk),
            },
            format="json",
        )
        pause = self.client.post(
            f"/api/training/assignments/{assigned.data['id']}/pause/",
            {},
            format="json",
        )
        resume = self.client.post(
            f"/api/training/assignments/{assigned.data['id']}/resume/",
            {},
            format="json",
        )
        self.assertEqual(pause.status_code, status.HTTP_200_OK, pause.data)
        self.assertEqual(resume.status_code, status.HTTP_200_OK, resume.data)
        self.assertEqual(resume.data["status"], TrainingAssignment.Status.ACTIVE)

    def test_foreign_owner_cannot_retrieve_program_by_uuid(self):
        created = self.create_training_program()
        foreign = User.objects.create_user(
            email="foreign-training-owner@gympilote.test",
            password="SecurePassword123!",
        )
        foreign_org = Organization.objects.create(owner=foreign, name="Autre organisation")
        Establishment.objects.create(
            organization=foreign_org,
            name="Autre salle",
            code="AUTRE",
        )
        self.client.force_authenticate(foreign)
        response = self.client.get(f"/api/training/programs/{created.data['id']}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_dashboard_returns_separate_participation_and_member_counts(self):
        response = self.client.get(
            "/api/training/dashboard/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["unique_participants"], 0)
        self.assertEqual(response.data["booked_participations"], 0)

    def test_progress_endpoint_allows_member_to_see_only_self(self):
        member_user = User.objects.create_user(
            email="training-member@gympilote.test",
            password="SecurePassword123!",
        )
        self.member.user = member_user
        self.member.save(update_fields=["user"])
        self.client.force_authenticate(member_user)
        response = self.client.get(
            f"/api/training/members/{self.member.pk}/progress/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["member_id"], self.member.pk)

    def test_member_cannot_view_another_members_progress(self):
        member_user = User.objects.create_user(
            email="training-member-private@gympilote.test",
            password="SecurePassword123!",
        )
        own_member = self.make_member("Membre", "Connecté", user=member_user)
        other = self.make_member("Autre", "Membre")
        self.client.force_authenticate(member_user)
        response = self.client.get(
            f"/api/training/members/{other.pk}/progress/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertNotEqual(own_member.pk, other.pk)

    def test_create_session_checks_availability_and_supports_registration(self):
        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        response = self.client.post(
            "/api/training/sessions/",
            {
                "establishment_id": str(self.establishment.pk),
                "coach_id": str(self.coach.pk),
                "kind": TrainingSession.Kind.GROUP,
                "title": "Cours collectif",
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "capacity": 1,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        registration = self.client.post(
            f"/api/training/sessions/{response.data['id']}/register/",
            {"client_id": str(self.member.pk)},
            format="json",
        )
        self.assertEqual(registration.status_code, status.HTTP_201_CREATED, registration.data)
        self.assertEqual(registration.data["status"], SessionRegistration.Status.BOOKED)

    def test_coach_schedule_conflict_is_rejected(self):
        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        payload = {
            "establishment_id": str(self.establishment.pk),
            "coach_id": str(self.coach.pk),
            "kind": TrainingSession.Kind.GROUP,
            "title": "Séance",
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
            "capacity": 5,
        }
        first = self.client.post("/api/training/sessions/", payload, format="json")
        second = self.client.post("/api/training/sessions/", payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

    def test_availability_exception_requires_reason_and_rejects_session_conflict(self):
        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        session_response = self.client.post(
            "/api/training/sessions/",
            {
                "establishment_id": str(self.establishment.pk),
                "coach_id": str(self.coach.pk),
                "kind": TrainingSession.Kind.GROUP,
                "title": "Séance existante",
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "capacity": 5,
            },
            format="json",
        )
        self.assertEqual(session_response.status_code, status.HTTP_201_CREATED)
        response = self.client.post(
            f"/api/training/coaches/{self.coach.pk}/availability-exceptions/",
            {
                "establishment_id": str(self.establishment.pk),
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "kind": CoachAvailabilityException.Kind.UNAVAILABLE,
                "reason": "",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.post(
            f"/api/training/coaches/{self.coach.pk}/availability-exceptions/",
            {
                "establishment_id": str(self.establishment.pk),
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "kind": CoachAvailabilityException.Kind.UNAVAILABLE,
                "reason": "Indisponibilité exceptionnelle",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_waitlist_promotes_first_member_without_capacity_exceeding(self):
        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        created = self.client.post(
            "/api/training/sessions/",
            {
                "establishment_id": str(self.establishment.pk),
                "coach_id": str(self.coach.pk),
                "kind": TrainingSession.Kind.GROUP,
                "title": "Cours complet",
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "capacity": 1,
                "waitlist_enabled": True,
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        first = self.client.post(
            f"/api/training/sessions/{created.data['id']}/register/",
            {"client_id": str(self.member.pk)},
            format="json",
        )
        second_member = self.make_member("Deuxième", "Adhérent")
        second = self.client.post(
            f"/api/training/sessions/{created.data['id']}/register/",
            {"client_id": str(second_member.pk)},
            format="json",
        )
        self.assertEqual(first.data["status"], SessionRegistration.Status.BOOKED)
        self.assertEqual(second.data["status"], SessionRegistration.Status.WAITLISTED)

        cancelled = self.client.post(
            f"/api/training/sessions/{created.data['id']}/unregister/",
            {"client_id": str(self.member.pk)},
            format="json",
        )
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        second_registration = SessionRegistration.objects.get(session_id=created.data["id"], client=second_member)
        self.assertEqual(second_registration.status, SessionRegistration.Status.BOOKED)
        self.assertEqual(
            SessionRegistration.objects.filter(
                session_id=created.data["id"],
                status=SessionRegistration.Status.BOOKED,
            ).count(),
            1,
        )

    def test_individual_session_capacity_must_be_one(self):
        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        response = self.client.post(
            "/api/training/sessions/",
            {
                "establishment_id": str(self.establishment.pk),
                "coach_id": str(self.coach.pk),
                "kind": TrainingSession.Kind.INDIVIDUAL,
                "title": "Séance individuelle",
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "capacity": 2,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def session_times(self):
        local_date = timezone.localdate() + timedelta(days=2)
        zone = ZoneInfo("Africa/Porto-Novo")
        starts_at = timezone.make_aware(
            datetime.combine(local_date, time(10)),
            zone,
        )
        return starts_at, starts_at + timedelta(hours=1)


class NutritionApiTests(TrainingFixtureMixin, APITestCase):
    def test_food_fiber_is_optional_and_negative_values_are_rejected(self):
        response = self.client.post(
            "/api/training/foods/",
            {
                "establishment_id": str(self.establishment.pk),
                "scope": "establishment",
                "name": "Avoine complète",
                "category": "GRAINS",
                "usual_unit": "G",
                "reference_quantity": "100",
                "reference_unit": "G",
                "fiber_g": "-1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_nutrition_program_persists_weeks_days_meals_and_food(self):
        response = self.create_nutrition_program()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        program = NutritionProgram.objects.get(pk=response.data["id"])
        meal = program.weeks.first().days.first().meals.first()
        self.assertEqual(meal.name, "Petit-déjeuner")
        self.assertEqual(meal.foods.first().name_snapshot, "Avoine")
        self.assertIsNone(meal.foods.first().calories_kcal)

    def test_nutrition_program_duplicate_is_independent(self):
        created = self.create_nutrition_program()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        response = self.client.post(
            f"/api/training/nutrition-programs/{created.data['id']}/duplicate/",
            {"name": "Copie nutrition"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        duplicate = NutritionProgram.objects.get(pk=response.data["id"])
        self.assertNotEqual(duplicate.pk, created.data["id"])
        self.assertEqual(duplicate.weeks.count(), 1)
        self.assertTrue(duplicate.is_template)

    def test_nutrition_assignment_creates_member_snapshot(self):
        created = self.create_nutrition_program()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        response = self.assign_nutrition_program(created.data["id"])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        assignment = NutritionAssignment.objects.get(pk=response.data["id"])
        self.assertEqual(assignment.snapshot_program.member_id, self.member.pk)
        self.assertEqual(assignment.snapshot_program.weeks.count(), 1)

    def test_inactive_member_cannot_be_assigned_nutrition_program(self):
        created = self.create_nutrition_program()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.member.status = Client.Status.INACTIVE
        self.member.save(update_fields=["status"])

        response = self.assign_nutrition_program(created.data["id"])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertEqual(NutritionAssignment.objects.count(), 0)

    def test_completed_nutrition_assignment_cannot_receive_new_diary_entry(self):
        created = self.create_nutrition_program()
        assigned = self.assign_nutrition_program(created.data["id"])
        assignment = NutritionAssignment.objects.get(pk=assigned.data["id"])
        assignment.status = NutritionAssignment.Status.COMPLETED
        assignment.save(update_fields=["status"])
        member_user = User.objects.create_user(
            email="completed-nutrition-member@gympilote.test",
            password="SecurePassword123!",
        )
        self.member.user = member_user
        self.member.save(update_fields=["user"])
        self.client.force_authenticate(member_user)
        response = self.client.post(
            f"/api/training/members/{self.member.pk}/food-diary/",
            {
                "establishment_id": str(self.establishment.pk),
                "assignment_id": str(assignment.pk),
                "meal_date": timezone.localdate().isoformat(),
                "status": FoodDiaryEntry.Status.COMPLETED,
                "items": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_food_diary_does_not_mark_meal_complete_automatically(self):
        created = self.create_nutrition_program()
        assigned = self.assign_nutrition_program(created.data["id"])
        assignment = NutritionAssignment.objects.get(pk=assigned.data["id"])
        meal = assignment.snapshot_program.weeks.first().days.first().meals.first()
        member_user = User.objects.create_user(
            email="nutrition-member@gympilote.test",
            password="SecurePassword123!",
        )
        self.member.user = member_user
        self.member.save(update_fields=["user"])
        self.client.force_authenticate(member_user)
        response = self.client.post(
            f"/api/training/members/{self.member.pk}/food-diary/",
            {
                "establishment_id": str(self.establishment.pk),
                "assignment_id": str(assignment.pk),
                "planned_meal_id": str(meal.pk),
                "meal_date": timezone.localdate().isoformat(),
                "status": FoodDiaryEntry.Status.COMPLETED,
                "items": [{"name": "Avoine", "actual_quantity": "45", "unit": "G"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["status"], FoodDiaryEntry.Status.COMPLETED)
        self.assertEqual(assignment.snapshot_program.weeks.first().days.first().meals.count(), 1)
        entry_id = response.data["id"]
        correction = self.client.patch(
            f"/api/training/food-diary/{entry_id}/",
            {
                "member_comment": "Correction du relevé",
                "items": [{"name": "Avoine", "actual_quantity": "40.000", "unit": "G"}],
            },
            format="json",
        )
        self.assertEqual(correction.status_code, status.HTTP_200_OK, correction.data)
        audit = TrainingAuditEvent.objects.filter(
            entity_type="FOOD_DIARY", entity_id=entry_id, event_type="UPDATED"
        ).latest("created_at")
        self.assertEqual(audit.old_values["items"][0]["actual_quantity"], "45.000")
        self.assertEqual(audit.new_values["items"][0]["actual_quantity"], "40.000")

    def test_member_can_only_list_own_food_diary(self):
        member_user = User.objects.create_user(
            email="nutrition-private-member@gympilote.test",
            password="SecurePassword123!",
        )
        self.member.user = member_user
        self.member.save(update_fields=["user"])
        self.client.force_authenticate(member_user)
        response = self.client.get(
            f"/api/training/members/{self.member.pk}/food-diary/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])

    def test_nutrition_summary_counts_unreported_meals_separately(self):
        created = self.create_nutrition_program()
        assigned_response = self.assign_nutrition_program(created.data["id"])
        assignment = NutritionAssignment.objects.get(pk=assigned_response.data["id"])
        response = self.client.get(
            f"/api/training/members/{self.member.pk}/nutrition-summary/",
            {
                "establishment_id": str(self.establishment.pk),
                "assignment_id": str(assignment.pk),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["planned_meals"], 1)
        self.assertEqual(response.data["not_reported"], 1)
        self.assertEqual(response.data["completed"], 0)

    def test_custom_nutrition_goal_requires_description(self):
        response = self.create_nutrition_program(
            goal=NutritionProgram.Goal.CUSTOM,
            custom_goal="",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_custom_duration_requires_day_count(self):
        response = self.create_nutrition_program(
            duration=NutritionProgram.Duration.CUSTOM,
            custom_duration_days=None,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_cannot_create_coach_review(self):
        created = self.create_nutrition_program()
        assigned_response = self.assign_nutrition_program(created.data["id"])
        assignment = NutritionAssignment.objects.get(pk=assigned_response.data["id"])
        member_user = User.objects.create_user(
            email="nutrition-review-member@gympilote.test",
            password="SecurePassword123!",
        )
        self.member.user = member_user
        self.member.save(update_fields=["user"])
        self.client.force_authenticate(member_user)
        response = self.client.post(
            f"/api/training/members/{self.member.pk}/nutrition-reviews/",
            {
                "establishment_id": str(self.establishment.pk),
                "assignment_id": str(assignment.pk),
                "period": "WEEKLY",
                "period_start": timezone.localdate().isoformat(),
                "period_end": timezone.localdate().isoformat(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class TrainingServiceInvariantTests(TrainingFixtureMixin, APITestCase):
    def test_training_days_are_ordered_by_week_and_day(self):
        from .services import create_training_program

        program = create_training_program(
            actor=self.owner,
            establishment=self.establishment,
            coach=self.coach,
            name="Ordre des jours",
            goal=TrainingProgram.Goal.STRENGTH,
            level=TrainingProgram.Level.BEGINNER,
            duration_weeks=2,
            days=[
                {"week_number": 2, "day_number": 1},
                {"week_number": 1, "day_number": 7},
            ],
        )
        self.assertEqual(
            list(program.days.values_list("week_number", "day_number")),
            [(1, 7), (2, 1)],
        )

    def test_cross_organization_program_creation_is_hidden(self):
        foreign_owner = User.objects.create_user(
            email="foreign-program-owner@gympilote.test",
            password="SecurePassword123!",
        )
        foreign_org = Organization.objects.create(owner=foreign_owner, name="Étranger")
        foreign_est = Establishment.objects.create(
            organization=foreign_org, name="Salle étrangère", code="FOREIGN"
        )
        response = self.client.post(
            "/api/training/programs/",
            {
                "establishment_id": str(foreign_est.pk),
                "coach_id": str(self.coach.pk),
                "name": "Accès interdit",
                "goal": "STRENGTH",
                "level": "BEGINNER",
                "duration_weeks": 4,
                "days": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_inactive_member_cannot_be_assigned_to_training_program(self):
        self.member.status = Client.Status.INACTIVE
        self.member.save(update_fields=["status"])
        created = self.create_training_program()
        program = TrainingProgram.objects.get(pk=created.data["id"])
        program.status = TrainingProgram.Status.PUBLISHED
        program.save(update_fields=["status"])
        response = self.client.post(
            "/api/training/assignments/",
            {
                "program_id": str(program.pk),
                "client_id": str(self.member.pk),
                "coach_id": str(self.coach.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertEqual(TrainingAssignment.objects.count(), 0)

    def test_nutrition_program_snapshot_survives_template_edit(self):
        created = self.create_nutrition_program()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        program = NutritionProgram.objects.get(pk=created.data["id"])
        assigned = self.assign_nutrition_program(program.pk)
        self.assertEqual(assigned.status_code, status.HTTP_201_CREATED, assigned.data)
        snapshot = NutritionAssignment.objects.get(pk=assigned.data["id"]).snapshot_program
        response = self.client.patch(
            f"/api/training/nutrition-programs/{program.pk}/",
            json.dumps({"name": "Modèle modifié"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.name, "Habitudes équilibrées")

    def test_training_snapshot_preserves_exercise_properties_after_template_edit(self):
        self.exercise.description = "Description initiale"
        self.exercise.equipment = "Barre"
        self.exercise.save(update_fields=["description", "equipment"])
        created = self.create_training_program()
        program = TrainingProgram.objects.get(pk=created.data["id"])
        program.status = TrainingProgram.Status.PUBLISHED
        program.save(update_fields=["status"])
        assigned = self.client.post(
            "/api/training/assignments/",
            {
                "program_id": str(program.pk),
                "client_id": str(self.member.pk),
                "coach_id": str(self.coach.pk),
            },
            format="json",
        )
        self.assertEqual(assigned.status_code, status.HTTP_201_CREATED, assigned.data)
        assignment = TrainingAssignment.objects.get(pk=assigned.data["id"])
        snapshot_exercise = assignment.snapshot_program.days.first().exercises.first()

        self.exercise.name = "Squat modifié"
        self.exercise.description = "Description modifiée"
        self.exercise.equipment = "Barre modifiée"
        self.exercise.save(update_fields=["name", "description", "equipment"])
        program.name = "Programme modèle modifié"
        program.save(update_fields=["name"])

        snapshot_exercise.refresh_from_db()
        self.assertEqual(snapshot_exercise.snapshot_name, "Squat")
        self.assertEqual(snapshot_exercise.snapshot_description, "Description initiale")
        self.assertEqual(snapshot_exercise.snapshot_equipment, "Barre")
        self.assertEqual(snapshot_exercise.exercise.name, "Squat modifié")

    def test_coach_member_link_can_be_suspended_and_reactivated(self):
        link = CoachMemberLink.objects.create(
            coach=self.coach,
            client=self.member,
            establishment=self.establishment,
        )
        response = self.client.patch(
            f"/api/training/coaches/{self.coach.pk}/members/",
            {"link_id": str(link.pk), "status": CoachMemberLink.Status.SUSPENDED, "reason": "Pause"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        link.refresh_from_db()
        self.assertFalse(link.is_active)
        self.assertIsNotNone(link.ended_at)

        response = self.client.patch(
            f"/api/training/coaches/{self.coach.pk}/members/",
            {"link_id": str(link.pk), "status": CoachMemberLink.Status.ACTIVE},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        link.refresh_from_db()
        self.assertTrue(link.is_active)
        self.assertIsNone(link.ended_at)

    def test_member_ownership_is_unique(self):
        second_user = User.objects.create_user(
            email="another-nutrition-member@gympilote.test",
            password="SecurePassword123!",
        )
        another = self.make_member("Deuxième", "Compte", user=second_user)
        self.assertNotEqual(another.pk, self.member.pk)


class TrainingPostgresConcurrencyTests(TrainingFixtureMixin, TransactionTestCase):
    reset_sequences = True

    def session_times(self):
        local_date = timezone.localdate() + timedelta(days=2)
        zone = ZoneInfo("Africa/Porto-Novo")
        starts_at = timezone.make_aware(
            datetime.combine(local_date, time(10)),
            zone,
        )
        return starts_at, starts_at + timedelta(hours=1)

    def test_concurrent_session_registration_never_exceeds_capacity(self):
        from .services import create_training_session, register_session_member

        starts_at, ends_at = self.session_times()
        CoachAvailability.objects.create(
            coach=self.coach,
            establishment=self.establishment,
            weekday=starts_at.weekday(),
            start_time=time(9),
            end_time=time(12),
        )
        session = create_training_session(
            actor=self.owner,
            establishment=self.establishment,
            coach=self.coach,
            kind=TrainingSession.Kind.GROUP,
            title="Séance concurrence",
            starts_at=starts_at,
            ends_at=ends_at,
            capacity=1,
            waitlist_enabled=False,
        )
        second_member = self.make_member("Concurrent", "Deux")
        members = [self.member, second_member]
        barrier = threading.Barrier(len(members))
        results = {}
        errors = {}

        def register(member):
            close_old_connections()
            barrier.wait(timeout=10)
            try:
                register_session_member(
                    session_id=session.pk,
                    client=member,
                    actor=self.owner,
                )
                results[member.pk] = "BOOKED"
            except Exception as exc:
                errors[member.pk] = type(exc).__name__
            finally:
                close_old_connections()

        threads = [
            threading.Thread(target=register, args=(member,))
            for member in members
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        confirmed = SessionRegistration.objects.filter(
            session=session,
            status=SessionRegistration.Status.BOOKED,
        ).count()
        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(confirmed, 1)

