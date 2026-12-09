# API — comptes et accès

Toutes les routes sont préfixées par `/api/`. Les listes sont paginées et
renvoient les éléments dans `results`.

Les détails d'authentification, CSRF, erreurs et environnements figurent dans
[authentication.md](./authentication.md) et [openapi.md](./openapi.md).
L'inventaire normalisé des routes, méthodes, permissions de classe et limites
de couverture est dans [api-audit.md](./api-audit.md). Le schéma JSON et les
interfaces Swagger/ReDoc sont disponibles sous `/api/schema/`,
`/api/docs/swagger/` et `/api/docs/redoc/` selon les règles d'accès décrites
dans `openapi.md`.

## Sessions et authentification

L'authentification utilise les sessions Django, sans JWT ni jeton persistant
côté navigateur.

1. `GET /api/auth/csrf/` fournit un jeton CSRF dans le corps JSON et pose le
   cookie CSRF HttpOnly.
2. `POST /api/auth/login/` reçoit `email` et `password`. La réponse contient
   le profil (`id`, `email`, nom, téléphone, statut, dates) et le nouveau
   `csrfToken` généré après rotation du secret à la connexion.
3. Envoyer le cookie de session automatiquement et `X-CSRFToken` sur les
   requêtes qui modifient des données.
4. `POST /api/auth/logout/` ferme la session.

Routes complémentaires :

- `GET/PATCH /api/auth/me/` : consulter ou modifier prénom, nom et téléphone.
  GET ajoute les organisations, établissements, rôles et permissions d'interface
  calculés depuis les affectations actives; ces informations restent indicatives
  et chaque endpoint vérifie ses propres permissions.
- `POST /api/auth/active-establishment/` : choisir un `establishment_id`
  appartenant à l'utilisateur; le choix est conservé dans la session.
- `POST /api/auth/change-password/` : `current_password`, `new_password`.
- `POST /api/auth/password-reset/` : demande de réinitialisation par e-mail.
- `POST /api/auth/password-reset/confirm/` : `uid`, `token`, `new_password`.
- `GET /api/accounts/roles/` : codes et libellés de rôles disponibles.

Les réponses de compte ne contiennent jamais de mot de passe. Une demande de
réinitialisation répond de la même façon qu'un compte existe ou non.

## Comptes

- `GET /api/accounts/?search=...` : comptes visibles dans les établissements
  administrés par l'utilisateur.
- `GET/PATCH /api/accounts/{uuid}/` : consulter ou modifier un profil autorisé.
- `POST /api/accounts/{uuid}/activate/` et
  `POST /api/accounts/{uuid}/deactivate/` : changer le statut d'un compte.

La création d'un nouveau compte employé se fait par acceptation d'une
invitation, pas par création directe avec un mot de passe transmis par un
administrateur.

## Affectations et invitations

- `GET/POST /api/establishments/{uuid}/members/` : lister ou affecter un compte
  existant. Le POST reçoit `email` et `role`.
- `GET/PATCH/DELETE /api/establishments/{uuid}/members/{membership_uuid}/` :
  consulter, changer le rôle/statut ou révoquer une affectation. DELETE
  désactive l'affectation sans supprimer son historique.
- `GET/POST /api/establishments/{uuid}/invitations/` : lister ou créer une
  invitation (`email`, `first_name`, `last_name`, `role`).
- `POST /api/establishments/{uuid}/invitations/{uuid}/revoke/` : révoquer une
  invitation en attente.
- `POST /api/auth/accept-invitation/` : accepter avec `token`; un nouveau
  compte doit également fournir `password`.

Les invitations expirent après sept jours, sont à usage unique et ne stockent
que l'empreinte SHA-256 du jeton. L'e-mail est envoyé par le backend Django
configuré; en développement, le backend console affiche le message dans le
terminal.

## Rôles

Les codes d'API sont `OWNER`, `ADMIN`, `MANAGER`, `RECEPTIONIST`, `CASHIER`,
`ACCOUNTANT`, `COACH` et `CLIENT`. Ils s'appuient sur les groupes de permissions
Django existants (`reception` est conservé comme groupe historique pour
`RECEPTIONIST`). Le propriétaire effectif reste déterminé par
`Organization.owner`; le rôle `OWNER` ne peut pas être attribué à un employé.

Un administrateur ou responsable ne peut gérer que les établissements auxquels
il est affecté, et ne peut attribuer un rôle d'autorité égale ou supérieure au
sien.

## Clients

Toutes les routes clients exigent une session authentifiée. La liste est paginée
et chaque dossier est filtré selon l'organisation ou les établissements
autorisés à l'utilisateur.

- `GET /api/clients/` : liste avec filtres facultatifs `organization_id`,
  `establishment_id`, `status`, `first_name`, `last_name`, `phone`, `email`,
  `code`, `created_after` et `created_before`; `search` recherche sur le nom,
  le code, les téléphones et l'e-mail.
- `GET /api/clients/search/?search=...` : recherche paginée, soumise au même
  filtrage et aux mêmes permissions que la liste.
- `POST /api/clients/` : crée un dossier avec `first_name`, `last_name`,
  `phone` et une liste non vide `establishment_ids`. `email` est facultatif.
  Le compte utilisateur `user` est facultatif et ne peut référencer qu'un
  compte actif affecté au rôle `CLIENT` dans l'un des établissements choisis.
  Le code client est généré automatiquement. La réponse peut inclure
  `possible_duplicates`; ces avertissements ne fusionnent jamais les dossiers.
- `GET/PATCH /api/clients/{uuid}/` : consulter ou modifier les informations
  autorisées. La photo est téléversée dans `profile_photo`; `null` la retire.
- `POST /api/clients/{uuid}/status/` : transitions vers `ACTIVE`, `INACTIVE`
  ou `BLOCKED`.
- `POST /api/clients/{uuid}/archive/` : archivage logique; la suppression
  définitive est désactivée.
- `GET/POST/DELETE /api/clients/{uuid}/establishments/` : lister, associer ou
  désactiver une association. POST/DELETE reçoivent `establishment_id`;
  DELETE conserve l'association comme inactive.
- `GET/POST /api/clients/{uuid}/emergency-contacts/` et
  `PATCH/DELETE /api/clients/{uuid}/emergency-contacts/{contact_uuid}/` :
  gérer les contacts autorisés. Un seul contact principal est conservé.
- `GET /api/clients/{uuid}/history/` : dossier et fréquentation des
  établissements existants; aucun historique d'abonnement ou de paiement n'est
  simulé.

Les notes internes sont omises des réponses et refusées en écriture sans la
permission `view_sensitive_client_data`. Les rôles `MANAGER` et `ADMIN` peuvent
les consulter dans leur périmètre; le propriétaire de l'organisation y a aussi
accès. Le rôle `RECEPTIONIST` ne les reçoit pas.

## Paiements, caisse et dépenses

Les ressources financières sont filtrées par établissement et nécessitent une
session authentifiée. Les recettes ne comprennent que les paiements confirmés;
les opérations en attente restent séparées.

- `GET /api/payment-methods/` : moyens intégrés (Espèces, MTN Mobile Money,
  Moov Money, Carte, Chèque, Virement).
- `GET/POST /api/payment-method-configs/?establishment_id={uuid}` :
  consultation/configuration par établissement (`payment_method_code`,
  `is_active`); modification réservée aux utilisateurs autorisés.
- `GET /api/financial-settings/?establishment_id={uuid}` et
  `PUT /api/financial-settings/` : consulter ou configurer les paramètres
  financiers, notamment l'activation par acompte et le seuil minimum. Le PUT
  reçoit aussi `establishment_id` et exige `manage_financial_settings`.
- `GET/POST /api/payments/` : consultation/création d'un paiement.
  La création accepte établissement, client, montant, devise et code du moyen;
  pour une souscription, fournir `subscription_id` et éventuellement
  `allocation_amount`. Les paiements commencent en `PENDING`.
- `POST /api/payments/{uuid}/confirm/`, `/cancel/` et `/fail/` :
  transitions explicites et auditées. Une confirmation de Mobile Money ou de
  carte exige une référence fournisseur; un chèque exige `instrument_status =
  CLEARED` et son numéro, un virement `CONFIRMED` avec banque, référence et
  date. Les informations de confirmation peuvent être fournies à l'action
  `/confirm/`.
- `POST /api/payments/{uuid}/allocate/` : affecter un versement en attente à une
  souscription (`subscription_id`, `amount`).
- `GET /api/payments/{uuid}/receipt/` : PDF du reçu; les impressions suivantes
  sont marquées DUPLICATA. `GET /api/receipts/{reference}/` permet aussi de
  consulter le reçu.
- `GET/POST /api/refunds/`, `POST /api/refunds/{uuid}/confirm/` et `/cancel/` :
  créer et traiter des remboursements traçables. `/fail/` marque un
  remboursement en attente échoué. Un remboursement confirmé conserve le
  paiement initial.
- `GET/POST /api/cash-registers/` : consulter/créer les caisses.
  `POST /api/cash-registers/{uuid}/open/` ouvre une session.
- `GET /api/cash-sessions/`, `GET /api/cash-sessions/{uuid}/summary/`,
  `POST .../close/`, `POST .../reopen/` et `GET/POST .../movements/` gèrent les
  sessions et mouvements. La clôture calcule le solde théorique au backend.
- `GET/POST /api/expense-categories/` et `GET/POST /api/expenses/` :
  catégories par organisation et création de dépenses. Les dépenses utilisent
  les actions `/submit/`, `/approve/`, `/pay/` et `/cancel/`; seul un brouillon
  est modifiable via PATCH.
- `GET/POST /api/expense-attachments/` téléverse un justificatif (PDF/JPEG/PNG,
  10 Mo maximum); `GET .../{uuid}/download/` exige une permission financière.
- `GET /api/financial-reports/dashboard/`, `/revenue/`, `/payments/`,
  `/expenses/`, `/cash/` et `/export/` : rapports paginés ou CSV selon la route.
  Les paramètres `period` acceptent `today`, `yesterday`, `this_week`,
  `this_month`, `last_month`, `this_year` ou `custom` avec `start`/`end`.
- `GET /api/financial-audit/` : journal en lecture seule réservé aux rôles
  disposant de la permission financière correspondante.

Le rôle `CASHIER` peut enregistrer et confirmer les paiements et gérer les
opérations de caisse, mais ne reçoit pas les permissions de rapports. Les
remboursements et dépenses confirmés ne sont jamais supprimés par l'API.

## Présences et contrôle d'accès

Toutes les routes `attendance` nécessitent une session et sont cloisonnées par
établissement. `POST /api/attendance/entry/` exige une clé
`idempotency_key`; `POST /api/attendance/exit/` clôt une présence ouverte.
`POST /api/attendance/check-access/` vérifie les droits et journalise le
résultat sans créer de présence. Les entrées exceptionnelles passent par
`POST /api/attendance/exceptional-entry/` et une permission spécifique.

Les listes, recherches, tentatives et rapports sont paginés ou filtrables par
période. Les règles détaillées, la forme des réponses, les motifs de refus et
les permissions figurent dans [attendance.md](./attendance.md).

## Entraînement et nutrition

L'API de la Phase 7 est préfixée par `/api/training/`. Elle couvre les coachs,
disponibilités, exercices, programmes et affectations sportifs, séances et
participants, entraînements réalisés, mesures et objectifs, aliments,
programmes nutritionnels, journaux de repas, bilans et tableaux de bord.

Exemples de routes:

- `/coaches/`, `/coaches/{uuid}/availability/`, `/exercises/`,
  `/programs/`, `/programs/{uuid}/duplicate/`, `/assignments/`.
- `/sessions/`, `/sessions/{uuid}/register/`, `/sessions/{uuid}/participants/`,
  `/workouts/`.
- `/members/{uuid}/progress/`, `/members/{uuid}/assessments/`,
  `/members/{uuid}/goals/`, `/dashboard/`, `/reports/`.
- `/foods/`, `/nutrition-programs/`, `/nutrition-assignments/`,
  `/members/{uuid}/food-diary/`, `/members/{uuid}/nutrition-progress/`,
  `/members/{uuid}/nutrition-summary/`, `/members/{uuid}/nutrition-reviews/`.
- `/coaches/{uuid}/members/` avec `GET`, `POST` et `PATCH`.
- `POST /nutrition-assignments/{uuid}/archive/`.

Les listes sont paginées. Les identifiants sont des UUID et les ressources sont
filtrées par l'organisation, l'établissement, le rôle et les relations de
suivi coach-membre. Le membre ne voit que ses propres progrès et son propre
journal. Les définitions des payloads et les règles de copie figée, d'accès et
de calcul du suivi alimentaire figurent dans [training.md](./training.md).

## Stocks, ventes et notifications

- `/api/inventory/categories/`, `/api/inventory/products/`,
  `/api/inventory/suppliers/`, `/api/inventory/purchase-orders/`,
  `/api/inventory/stocks/`, `/api/inventory/movements/`,
  `/api/inventory/transfers/`, `/api/inventory/inventories/`.
- `/api/sales/sales/`, `/api/sales/returns/`, `/api/sales/reports/`.
- `/api/notifications/notifications/`,
  `/api/notifications/preferences/`, `/api/notifications/providers/`,
  `/api/notifications/templates/`, `/api/notifications/deliveries/`.

Toutes les ressources privées sont filtrées par organisation ou établissement.
Les paiements de vente passent obligatoirement par le module Finance; les
notifications externes sont différées et peuvent échouer sans bloquer la vente.
