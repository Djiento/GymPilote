# Phase 7 — Entraînement et nutrition

Toutes les routes sont sous `/api/training/` et utilisent l'authentification
par session existante. Les listes DRF sont paginées. Les identifiants sont des
UUID. Les requêtes d'écriture doivent envoyer le cookie de session et le
jeton CSRF.

## Sécurité et périmètre

- Les ressources sont filtrées par établissement et organisation côté serveur;
  connaître un UUID ne donne pas accès à l'objet.
- Les propriétaires et administrateurs sont limités à leurs organisations ou
  établissements autorisés.
- Un coach ne consulte et ne modifie que ses programmes, séances et membres
  explicitement suivis. Un membre ne consulte que ses données personnelles.
- Les mesures corporelles, évaluations, commentaires de coach et journaux
  alimentaires sont réservés au membre concerné et aux personnels autorisés.
- Un rôle de réception ne reçoit pas les permissions d'accès aux mesures et
  aux données nutritionnelles.
- Le module consigne les créations et transitions importantes dans
  `TrainingAuditEvent`; les transitions d'affectation conservent également
  `TrainingAssignmentEvent`.
- Le catalogue alimentaire n'invente aucune valeur nutritionnelle. Les
  calories et macronutriments sont facultatifs et se rapportent à une quantité
  et une unité de référence explicites. Les fibres sont stockées dans
  `fiber_g`, facultativement, avec une contrainte non négative.
- GymPilote fournit un accompagnement sportif général, pas un diagnostic ni une
  prescription médicale.

## Coachs et disponibilités

- `GET/POST /coaches/`
- `GET/PATCH /coaches/{uuid}/`
- `GET/PUT /coaches/{uuid}/availability/?establishment_id={uuid}`; PUT reçoit
  `{"slots":[{"weekday":1,"start_time":"09:00","end_time":"12:00"}]}`.
- `POST /coaches/{uuid}/availability-exceptions/` reçoit
- `PUT /coaches/{uuid}/availability-exceptions/`
- `DELETE /coaches/{uuid}/availability-exceptions/?exception_id={uuid}` reçoit
  `establishment_id`, `starts_at`, `ends_at`, `kind` (`UNAVAILABLE` ou
  `AVAILABLE`) et éventuellement `reason`.
- `GET/POST/PATCH /coach-specialties/`
- `GET/POST/PATCH /coaches/{uuid}/members/`

Le compte d'authentification existant est réutilisé. La création du profil
exige un utilisateur actif avec un rôle Coach dans au moins un établissement
sélectionné. Les dérogations de planning exigent une permission dédiée et un
motif.

Une exception de disponibilité doit avoir un motif, concerner un coach actif
affecté à l'établissement, respecter son fuseau horaire et ses périodes. Une
exception indisponible ne peut pas chevaucher une séance planifiée ou en cours.

Les relations coach-membre sont historisées. `POST /coaches/{uuid}/members/`
avec `establishment_id` et `member_id` rattache un adhérent autorisé.
`PATCH` avec `link_id`, `status` (`SUSPENDED`, `COMPLETED`, `CANCELLED`,
`ACTIVE`) et `reason` suspend, termine ou réactive le rattachement.

## Exercices et programmes sportifs

- `GET/POST /exercises/`, `GET/PATCH /exercises/{uuid}/`
- `GET/POST /programs/`, `GET/PATCH /programs/{uuid}/`
- `POST /programs/{uuid}/duplicate/`
- `GET/POST /assignments/`, `GET /assignments/{uuid}/`
- `POST /assignments/{uuid}/pause/`, `/resume/`, `/complete/`

La création d'un programme reçoit `establishment_id`, `coach_id`, les champs
du programme et un tableau `days`. Chaque journée porte `week_number`,
`day_number` (1 à 7) et ses `exercises`; chaque exercice référence `exercise_id`
et `position`, avec séries, répétitions, charge, durée, distance et repos
facultatifs. Un programme ne peut être attribué que s'il est publié et contient
au moins un exercice. L'attribution crée une copie indépendante figée.

L'affectation reçoit `program_id`, `client_id`, `coach_id`, puis les dates et
commentaires facultatifs. Seuls les membres actifs et rattachés à
l'établissement peuvent recevoir un programme. Les pauses, reprises et
terminaisons sont des transitions auditées; les affectations ne sont pas
supprimées.

## Séances, inscriptions et entraînements

- `GET/POST /sessions/`, `GET/PATCH /sessions/{uuid}/`
- `POST /sessions/{uuid}/cancel/`
- `POST /sessions/{uuid}/register/`, `/unregister/`
- `GET /sessions/{uuid}/participants/`
- `POST /sessions/{uuid}/participants/{registration_uuid}/attendance/`
- `GET/POST /workouts/`, `GET/PATCH /workouts/{uuid}/`

Les horaires doivent inclure leur fuseau. Le service vérifie les disponibilités,
les exceptions et les chevauchements du coach; un responsable autorisé peut
outrepasser la disponibilité avec un motif. Les inscriptions sont
transactionnelles, verrouillent la séance et le membre, empêchent les doubles
réservations temporelles et respectent la capacité. La liste d'attente est
promue lors d'une désinscription.

L'enregistrement sportif réel est séparé des objectifs du programme. Chaque
exercice réalisé peut stocker plusieurs séries et les valeurs effectivement
réalisées. Un membre peut soumettre son entraînement et son commentaire; seul
un coach autorisé peut le valider ou modifier les exercices.

## Mesures, objectifs et tableau de bord

- `GET /members/{member_uuid}/progress/?establishment_id={uuid}`
- `GET/POST /members/{member_uuid}/assessments/`
- `GET/POST /members/{member_uuid}/goals/`
- `PATCH /goals/{goal_uuid}/`
- `GET /dashboard/?establishment_id={uuid}&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
- `GET /reports/?establishment_id={uuid}&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Les évaluations sont historisées; une nouvelle mesure ne remplace jamais une
mesure précédente. Les valeurs sont décimales. Le tableau de bord distingue les
membres uniques des participations, compte séances réalisées/annulées,
entraînements récents et affectations proches de leur échéance. Les dates de
période sont validées par l'API.

## Nutrition

- `GET/POST /foods/`, `GET/PATCH /foods/{uuid}/`
- `GET/POST /nutrition-programs/`, `GET/PATCH /nutrition-programs/{uuid}/`
- `POST /nutrition-programs/{uuid}/duplicate/`, `/assign/`
- `GET /nutrition-assignments/`, `GET /nutrition-assignments/{uuid}/`
- `POST /nutrition-assignments/{uuid}/pause/`, `/resume/`, `/complete/`
- `POST /nutrition-assignments/{uuid}/archive/`
- `GET/POST /members/{member_uuid}/food-diary/`
- `PATCH /food-diary/{entry_uuid}/`
- `GET /members/{member_uuid}/nutrition-progress/`
- `GET /members/{member_uuid}/nutrition-summary/?establishment_id={uuid}&assignment_id={uuid}`
- `POST /members/{member_uuid}/nutrition-reviews/`

Les programmes sont organisés semaine → jour → repas → aliments. Les aliments
personnalisés peuvent être créés au niveau d'une organisation
(`scope=organization`) ou d'un établissement (`scope=establishment`), en
fournissant toujours un établissement autorisé pour vérifier le périmètre.
L'attribution crée un snapshot indépendant du modèle et est réservée aux
membres actifs rattachés à l'établissement.

Le journal alimentaire représente les consommations réelles, indépendamment
des repas prévus. Une journée sans entrée reste non renseignée; elle n'est pas
comptée comme un repas sauté. Le résumé distingue repas réalisés,
partiellement réalisés, sautés et non renseignés. Le taux de suivi ne confond
pas absence de déclaration et non-respect.

## Exemples

Créer un programme sportif:

```json
{
  "establishment_id": "UUID",
  "coach_id": "UUID",
  "name": "Force générale",
  "goal": "STRENGTH",
  "level": "BEGINNER",
  "duration_weeks": 8,
  "days": [
    {
      "week_number": 1,
      "day_number": 1,
      "exercises": [
        {"exercise_id": "UUID", "position": 1, "sets": 3, "repetitions": "8-10"}
      ]
    }
  ]
}
```

Créer un programme nutritionnel:

```json
{
  "establishment_id": "UUID",
  "coach_id": "UUID",
  "name": "Habitudes équilibrées",
  "goal": "HABITS",
  "duration": "1M",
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
                {"name_snapshot": "Avoine", "quantity": "50", "unit": "G", "position": 1}
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

Les contrôles backend:

```bash
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test training --keepdb
python manage.py test --keepdb
```

`--keepdb` préserve la base de test existante; il ne réinitialise pas la base
applicative.
