# Phase 11.3 — Coachs, entraînement et nutrition

## Écrans terminés ou complétés

- `/coaches` liste les profils visibles; `/coaches/[id]` consulte un profil, modifie les informations et spécialités lorsque la permission le permet, gère les disponibilités hebdomadaires et consulte/pagine les adhérents suivis. Les opérations passent par les routes de détail Coach et Django confirme les changements.
- `/training` inclut exercices, programmes, affectations, séances et entraînements réels. Le formulaire d’édition d’un modèle transmet les jours et exercices chargés, avec leurs champs prévus et leur ordre. Le service Django incrémente la version et laisse intactes les copies snapshot attribuées; un snapshot n’est pas éditable depuis la liste des modèles.
- Les vues liste/calendrier des séances et les actions participants, liste d’attente, inscription, désinscription et présence restent connectées aux routes de séances. Le calendrier est explicitement limité aux résultats chargés par la page d’API.
- L’historique d’un adhérent utilise des endpoints paginés pour les entraînements, mesures/évaluations et objectifs. L’interface suit les pages Django et indique le nombre de résultats retournés. Le résumé de progression reste identifié comme un résumé limité par l’API, pas comme un historique complet.
- Le journal nutritionnel permet de filtrer par dates au moyen des paramètres serveur et de parcourir les pages. Les statuts Prévu, Réalisé, Partiellement réalisé, Ignoré et Non renseigné restent distincts. Une correction des consommations réellement déclarées transmet les éléments corrigés à l’API; le journal d’audit backend enregistre désormais les anciennes et nouvelles valeurs de ses aliments et quantités.
- L’adhérence est demandée au backend pour une affectation et une période choisies. Le taux affiché provient de `nutrition-summary`; les repas non renseignés sont exclus de son calcul, et l’absence de données suivies affiche « Non calculable ».
- `/nutrition` crée des programmes avec une composition initiale de semaines/jours/repas, crée et affecte des snapshots, et permet les transitions des affectations. L’édition complète de la composition d’un programme nutritionnel existant reste limitée aux métadonnées; elle est signalée ci-dessous.
- Les fiches adhérent conservent les onglets de la Phase 11.2 et exposent les données sportives/nutritionnelles autorisées. Les mesures et consommations détaillées sont chargées via les endpoints de listes paginées plutôt que déduites des tableaux courts de résumé.

## Endpoints utilisés

Les appels sont centralisés dans `frontend/src/lib/domain-api.ts`, avec la session Django et CSRF :

- Coachs : `/api/training/coaches/`, détail, `/{id}/availability/`, `/{id}/members/`.
- Programmes sportifs : `/api/training/programs/` et PATCH détail avec `days` imbriqués; affectations : `/api/training/assignments/` et actions.
- Séances : `/api/training/sessions/`, participants, inscription/désinscription, annulation et présence.
- Progression : `/api/training/workouts/?client_id=…&establishment_id=…&page=…`, `/members/{id}/assessments/?establishment_id=…&page=…`, `/members/{id}/goals/?establishment_id=…&page=…`.
- Nutrition : `/members/{id}/food-diary/` avec `page`, `start_date` et `end_date`; correction via `/food-diary/{id}/`; indicateur via `/members/{id}/nutrition-summary/` avec `assignment_id` et dates.

Le filtre facultatif `client_id` et `establishment_id` du GET des entraînements limite un queryset déjà autorisé par les permissions existantes; il ne donne pas accès à des dossiers hors périmètre. Les tests Django de permissions restent l’autorité pour l’isolation organisation/établissement.

## Permissions

Les menus et actions frontend utilisent les permissions renvoyées par Django, notamment `view_coachprofile`, `manage_coachprofile`, `manage_coach_availability`, `view_training_progress`, `manage_training_program`, `assign_training_program`, `manage_training_session`, `view_nutrition_progress`, `manage_nutrition_program` et `manage_food_diary`. Le backend refait les contrôles sur toutes les requêtes. Les listes de progression montrent les pages réellement chargées; le calendrier et les résumés courts ne sont pas présentés comme exhaustifs.

## Limites restantes

- Le formulaire nutritionnel peut créer un arbre semaines/jours/repas et les affectations sont snapshotées, mais l’édition de l’arbre imbriqué d’un programme existant n’est pas encore disponible.
- Les filtres temporels serveur sont disponibles dans le journal nutritionnel et dans le résumé d’adhérence. Les endpoints d’évaluations/objectifs n’exposent ici que leur pagination; aucune période non prise en charge n’est simulée côté navigateur.
- Plusieurs écrans de catalogue de la Phase 11.3 utilisent encore la première page des listes paginées sans contrôle de page. Ils n’affichent donc pas une affirmation d’exhaustivité. La pagination complète reste à harmoniser sur ces listes.
- Le test frontend couvre les contrats API (détail coach, édition structurée, CSRF, pagination et correction du journal); les contrôles d’isolation et de permissions sont vérifiés par Django.

## Vérifications

Frontend : `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run build` (Webpack). Backend, depuis `backend/` avec le virtualenv du backend : `.venv/bin/python manage.py check`, `.venv/bin/python manage.py makemigrations --check --dry-run`, `.venv/bin/python manage.py test --keepdb`. Les résultats exacts de la validation sont consignés dans le compte rendu de livraison. L’extension de l’audit du journal ne nécessite aucune migration.
