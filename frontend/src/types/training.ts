import type { ApiList } from "@/types/domain";

export type CoachSpecialty = { id: string; organization: string | null; name: string; is_active: boolean };
export type CoachProfile = {
  id: string; organization: string; user: string; specialties: string[]; bio: string;
  certifications: string; experience_years: number | null; professional_phone: string;
  nutrition_qualification: string; is_nutrition_professional: boolean;
  photo: string | null; is_active: boolean; created_at: string; updated_at: string;
};
export type CoachAvailability = { id: string; establishment: string; weekday: number; start_time: string; end_time: string; is_available: boolean };
export type CoachMemberLink = {
  id: string; coach: string; coach_name: string; client: string; member_name: string;
  establishment: string; status: "ACTIVE" | "SUSPENDED" | "COMPLETED" | "CANCELLED";
  is_active: boolean; started_at: string; ended_at: string | null; reason: string; created_at: string;
};

export type Exercise = {
  id: string; organization: string | null; name: string; description: string;
  primary_muscle_group: string; secondary_muscle_groups: string[]; exercise_type: string;
  difficulty: string; equipment: string; instructions: string; safety_tips: string;
  indicative_duration_seconds: number | null; measurement_unit: string;
  illustration: string | null; is_active: boolean; created_at: string; updated_at: string;
};
export type TrainingProgramExercise = {
  id: string; exercise: string; exercise_name: string; position: number; sets: number | null;
  repetitions: string; target_load_kg: string | null; duration_seconds: number | null;
  distance_meters: string | null; rest_seconds: number | null; instructions: string;
  snapshot_name: string; snapshot_description: string; snapshot_primary_muscle_group: string;
  snapshot_exercise_type: string; snapshot_difficulty: string; snapshot_equipment: string;
  snapshot_instructions: string; snapshot_safety_tips: string;
};
export type TrainingProgramDay = { id: string; week_number: number; day_number: number; title: string; notes: string; exercises: TrainingProgramExercise[] };
export type TrainingProgram = {
  id: string; organization: string; establishment: string; coach: string; name: string;
  description: string; goal: string; custom_goal: string; level: string; duration_weeks: number;
  status: "DRAFT" | "PUBLISHED" | "ARCHIVED"; source_program: string | null;
  snapshot_for_client: string | null; version: number; days: unknown[];
  program_days: TrainingProgramDay[]; created_at: string; updated_at: string;
};
export type TrainingAssignment = {
  id: string; organization: string; establishment: string; client: string; coach: string;
  source_program: string; snapshot_program: string; start_date: string; planned_end_date: string | null;
  individual_goal: string; comments: string; status: "DRAFT" | "ACTIVE" | "COMPLETED" | "PAUSED" | "CANCELLED";
  created_at: string; updated_at: string;
};
export type TrainingSession = {
  id: string; organization: string; establishment: string; coach: string; kind: "INDIVIDUAL" | "GROUP";
  title: string; description: string; starts_at: string; ends_at: string; capacity: number;
  waitlist_enabled: boolean; room: string; status: "SCHEDULED" | "IN_PROGRESS" | "COMPLETED" | "CANCELLED";
  comments: string; override_availability: boolean; availability_override_reason: string;
  created_at: string; updated_at: string;
};
export type SessionRegistration = {
  id: string; session: string; client: string; client_name: string; client_code: string;
  status: "BOOKED" | "WAITLISTED" | "CANCELLED" | "ATTENDED" | "NO_SHOW";
  waitlist_position: number | null; attendance: string | null; registered_at: string; cancelled_at: string | null;
};
export type WorkoutSet = { id: string; set_number: number; repetitions: number | null; load_kg: string | null; duration_seconds: number | null; distance_meters: string | null; rest_seconds: number | null };
export type WorkoutExercise = { id: string; exercise: string; position: number; notes: string; sets: WorkoutSet[] };
export type WorkoutLog = {
  id: string; organization: string; establishment: string; client: string; coach: string | null;
  assignment: string | null; scheduled_session: string | null; performed_at: string;
  perceived_difficulty: number | null; coach_comment: string; member_comment: string;
  status: "DRAFT" | "SUBMITTED" | "VALIDATED"; exercises: WorkoutExercise[];
  created_at: string; updated_at: string;
};

export type Food = {
  id: string; organization: string | null; establishment: string | null; name: string;
  category: string; description: string; usual_unit: string; reference_quantity: string | null;
  reference_unit: string; calories_kcal: string | null; protein_g: string | null;
  carbohydrates_g: string | null; fat_g: string | null; fiber_g: string | null;
  is_active: boolean; created_at: string; updated_at: string;
};
export type NutritionProgram = {
  id: string; organization: string; establishment: string | null; coach: string | null;
  member: string | null; name: string; description: string; goal: string; custom_goal: string;
  duration: "1W" | "1M" | "3M" | "6M" | "1Y" | "CUSTOM";
  custom_duration_days: number | null; starts_on: string | null; ends_on: string | null;
  status: string; is_template: boolean; general_recommendations: string;
  professional_qualified: boolean; source_program: string | null; snapshot_for_member: string | null;
  version: number; weeks: unknown[]; nutrition_weeks: unknown[];
  created_at: string; updated_at: string;
};
export type NutritionAssignment = {
  id: string; organization: string; establishment: string; member: string; coach: string;
  source_program: string; snapshot_program: string; starts_on: string; ends_on: string | null;
  individual_goal: string; observations: string; status: string;
  created_at: string; updated_at: string;
};
export type FoodDiaryEntry = {
  id: string; member: string; assignment: string | null; planned_meal: string | null;
  consumed_at: string | null; meal_date: string; meal_name: string;
  status: "PLANNED" | "COMPLETED" | "PARTIALLY_COMPLETED" | "SKIPPED" | "NOT_REPORTED";
  member_comment: string; coach_observation: string; items: { id: string; food: string | null; name: string; actual_quantity: string | null; unit: string; comment: string }[];
  created_at: string; updated_at: string;
};
export type TrainingDashboard = {
  active_coaches: number; active_training_programs: number; members_followed: number;
  active_nutrition_assignments: number; training_assignments_expiring_in_30_days: number;
  nutrition_assignments_expiring_in_30_days: number; members_without_workout_in_30_days: number;
  scheduled_sessions: number; completed_sessions: number; cancelled_sessions: number;
  booked_participations: number; participation_rate: number | null; unique_participants: number;
  completed_workouts: number;
};
export type ProgressSummary = Record<string, unknown>;
export type TrainingList<T> = ApiList<T>;
