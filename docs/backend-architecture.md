# Architecture du backend

## Runtime réellement présent

`backend/config/settings.py` configure Django 5.2, DRF, drf-yasg, PostgreSQL,
sessions, CSRF, pagination DRF de 25 et limites DRF. WSGI et ASGI sont
déclarés (`config.wsgi.application`, `config.asgi.application`); aucun serveur
WSGI/ASGI de production n’est installé dans `requirements.txt` actuellement.
Ne pas lancer `runserver` en production.

Les URL principales sont incluses sous `/api/`; les routeurs par domaine sont
dans chaque `urls.py`. La configuration OpenAPI est générée par drf-yasg.
L’application expose `/api/schema/`, `/api/docs/swagger/` et
`/api/docs/redoc/` avec contrôle d’accès défini dans `core.permissions`.

## Applications

| Application | Responsabilité / modèles principaux | Services et interface |
|---|---|---|
| `core` | Permissions communes, génération OpenAPI et utilitaires | `core/permissions.py`, `core/openapi.py` |
| `accounts` | `User`, rôles, authentification, invitations, profil/session | Services de compte; routes d’authentification et comptes |
| `organizations` | `Organization`, `OrganizationSettings` | Paramètres propriétaire; routes organisations |
| `establishments` | `Establishment`, membres, invitations, paramètres | Périmètre d’accès aux établissements |
| `clients` | Dossiers client, liens établissement, contacts d’urgence | Services de dossiers, fichiers photo; routes clients |
| `subscriptions` | Formules, prix, souscriptions, pauses, événements | `services.py`; commande `sync_subscription_statuses` |
| `finance` | Paiements, remboursements, caisse, dépenses, reçus, audit | Sous-modules `models/`; services et rapports financiers |
| `attendance` | Présences, tentatives d’accès, événements et politiques | Contrôle d’accès et rapports |
| `training` | Coachs, exercices, programmes, séances, nutrition, progression | `models/` et `services/`; tableaux de bord |
| `inventory` | Produits, fournisseurs, achats, stocks, transferts, inventaires | Services transactionnels de stock et réception |
| `sales` | Ventes, lignes, retours | Services transactionnels de vente et remboursement |
| `notifications` | Notifications locales, fournisseurs, modèles, livraisons | Adaptateurs externes; commande worker `process_notifications` |

### Catalogue des modèles présent au runtime

Cette liste a été produite depuis le registre des applications Django le
7 décembre 2026. Elle ne remplace pas les champs et relations du code.

| Application | Modèles enregistrés |
|---|---|
| `core` | Aucun modèle métier |
| `accounts` | User |
| `organizations` | Organization, OrganizationSettings |
| `establishments` | Establishment, EstablishmentMembership, StaffInvitation, EstablishmentSettings |
| `clients` | Client, ClientEstablishment, EmergencyContact |
| `subscriptions` | SubscriptionPlan, SubscriptionPlanAvailability, SubscriptionPlanPrice, Subscription, SubscriptionEstablishment, SubscriptionPause, SubscriptionEvent |
| `finance` | CashRegister, CashSession, CashSessionClosure, CashMovement, ExpenseCategory, Expense, ExpenseAttachment, PaymentMethod, EstablishmentPaymentMethod, FinancialSettings, Payment, PaymentAllocation, Refund, Receipt, ReceiptPrintEvent, RefundReceipt, FinancialAuditEvent |
| `attendance` | Attendance, AccessAttempt, AttendanceEvent, AccessPolicy |
| `training` | CoachSpecialty, CoachProfile, CoachEstablishment, CoachMemberLink, CoachAvailability, CoachAvailabilityException, Exercise, Food, NutritionProgram, NutritionWeek, NutritionDay, NutritionMeal, MealFood, MealFoodAlternative, NutritionAssignment, FoodDiaryEntry, FoodDiaryItem, NutritionReview, ProgressAssessment, ProgressGoal, TrainingAuditEvent, TrainingProgram, TrainingProgramDay, TrainingProgramExercise, TrainingAssignment, TrainingAssignmentEvent, TrainingSession, SessionRegistration, WorkoutLog, WorkoutExerciseLog, WorkoutSetLog, WorkoutCorrection |
| `inventory` | ProductCategory, Product, Supplier, PurchaseOrder, PurchaseOrderLine, PurchaseReceipt, PurchaseReceiptLine, StockBalance, StockMovement, StockTransfer, StockTransferLine, InventorySession, InventoryLine |
| `sales` | Sale, SaleLine, SaleReturn, SaleReturnLine |
| `notifications` | Notification, NotificationPreference, ExternalProvider, MessageTemplate, NotificationDelivery |

## Interfaces, services et dépendances

Les applications Django possèdent leurs propres `urls.py`, `views.py` et
`serializers.py`; les domaines à règles d’accès exposent aussi
`permissions.py`. Des services métier sont présents dans accounts,
establishments, clients, subscriptions, finance, attendance, inventory, sales
et notifications. Training distribue les siens dans
`training/services/{coaches,programs,sessions,workouts,progress,nutrition}.py`.
Organizations regroupe ses opérations dans vues et serializers plutôt qu’un
fichier `services.py` distinct.

| Domaine | Dépendances principales constatées |
|---|---|
| Organisations / établissements / comptes | Utilisateur Django, groupes de rôle, affectations établissement |
| Clients | Organisations, établissements, comptes et contacts |
| Abonnements | Clients, formules/prix, établissements, paiements et journal d’événements |
| Finance | Organisation/établissement, clients, abonnements, paiements, caisse et audit |
| Présences | Client, souscription, établissement et compte agent |
| Entraînement | Coach, établissement, clients, présences/séances et nutrition |
| Inventaire | Organisation, établissement, fournisseur, produit et stock |
| Ventes | Produit/stock, établissement, client et paiement/remboursement finance |
| Notifications | Organisation, compte destinataire, fournisseur, modèle et livraison |

Les responsabilités détaillées des routes et serializers sont complétées par
[l’inventaire API](api-audit.md) et [OpenAPI](openapi.md), dont la table
normalisée décrit URL, méthodes, vue, permission déclarée, serializer,
pagination et statut de couverture pour les routes inventoriées. Cela ne
garantit pas l’exhaustivité de tous les appels d’un service ou contrôles objet.
Les domaines métier partagent les identifiants d’organisation, établissement,
client et compte; la direction exacte des relations est illustrée dans
[le modèle](data-model.md).

## Traitements hors requête

- `python manage.py process_notifications` traite un lot puis quitte.
- `python manage.py process_notifications --loop --interval 30` boucle avec
  une taille de lot par défaut de 100 et reprise après bail dépassé. Prévoir un
  unique service supervisé, ou tester soigneusement les workers concurrents.
- `python manage.py sync_subscription_statuses` met à jour états démarrés et
  expirés; aucun scheduler de production n’est configuré.
- Les groupes et méthodes de paiement par défaut sont créés via des signaux
  `post_migrate` dans `accounts/apps.py` et `finance/apps.py`.

## Fichiers et observabilité

Les fichiers médias sont sous `backend/media` en développement; les fichiers
statiques collectés vont dans `backend/staticfiles`. `.gitignore` exclut media,
staticfiles et `.env`. Aucun `LOGGING` structuré ni mécanisme de rotation
n’est configuré dans les settings. Le serveur de production devra capturer
stdout/stderr et faire tourner les journaux sans conserver secrets ni données
personnelles inutiles.

## Répertoires

Les applications restent sous `backend/`. Les modèles répartis en sous-dossiers
dans `finance`, `training` et `attendance` sont importés par l’application
Django; ce document ne propose aucun déplacement ni refonte.
