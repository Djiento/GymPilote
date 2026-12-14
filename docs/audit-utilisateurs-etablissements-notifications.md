# Audit fonctionnel et technique — Utilisateurs, établissements, notifications, langues et devises

Date de l’audit : 11 décembre 2026

Périmètre : backend Django/DRF, frontend Next.js, modèles, migrations, routes API, permissions, services, composants et pages existants.

## 1. Synthèse exécutive

### Bilan global

| Domaine | État global | Conclusion |
|---|---|---|
| Comptes utilisateur | Partiel | La liste, la fiche, la modification, la désactivation et les invitations sont disponibles. La création directe, le renvoi d’invitation et un historique global des actions restent absents. |
| Invitations | Partiel | Création, acceptation, révocation et expiration existent côté backend. Le frontend couvre la création et la révocation, pas le renvoi ni une confirmation de livraison externe. |
| Memberships et rôles | Partiel à opérationnel | Les affectations par établissement, les changements de rôle, la désactivation de membership et les règles de rang sont implémentés côté backend. L’agrégation frontend demeure plus coûteuse que nécessaire. |
| Établissements | Opérationnel | Liste, création propriétaire, modification, branding, devise, fuseau, activation/désactivation et choix du contexte actif existent. |
| Préférence d’établissement | Absent | Le contexte actif est stocké uniquement dans la session Django et n’est pas conservé comme préférence personnelle. |
| Notifications internes | Partiel | Le stockage, la pagination, la lecture et la déduplication sont opérationnels. Les relais automatiques vers les événements métier ne sont pas intégrés. |
| Livraisons externes | Partiel | Outbox, retry, journaux, Twilio SMS et WhatsApp Cloud existent, mais les fournisseurs ne sont pas entièrement configurables depuis l’interface et aucun adaptateur email externe n’est utilisé par l’outbox. |
| Langues | Absent | Aucun i18n frontend, aucun champ de langue utilisateur et aucun catalogue bilingue complet. |
| Devises opérationnelles | Opérationnel | Chaque établissement possède une devise, avec validation contre les montants financiers opérationnels. |
| Devise d’affichage | Absent | Aucun modèle utilisateur ni service de change de préférence d’affichage. |

---

## 2. Utilisateurs et création de comptes

### 2.1 Inventaire des API

| URL réelle | Méthode | Application | Permission | Entrées | Sorties | Frontend actuel |
|---|---|---|---|---|---|---|
| `/api/accounts/` | GET | accounts | `IsAuthenticated`; queryset administratif | `search`, `page` | Comptes paginés | `/users` |
| `/api/accounts/{id}/` | GET/PATCH | accounts | Propriétaire/gestionnaire selon permissions | Prénom, nom, téléphone | Compte | Fiche utilisateur |
| `/api/accounts/{id}/activate/` | POST | accounts | `can_manage_user_account` | Corps `{}` | Message | Bouton Activer |
| `/api/accounts/{id}/deactivate/` | POST | accounts | `can_manage_user_account` | Corps `{}` | Message | Bouton Désactiver |
| `/api/accounts/roles/` | GET | accounts | Authentifié | Aucune | Rôles et libellés | Sélecteurs |
| `/api/auth/me/` | GET/PATCH | accounts | Authentifié | Profil courant/PATCH limité | Compte, rôles, permissions, établissements | Session et préférences |
| `/api/auth/active-establishment/` | POST | accounts | Authentifié | `establishment_id` | Identifiant actif | Sélecteur |
| `/api/auth/accept-invitation/` | POST | accounts | Anonyme/authentifié selon invitation | `token`, mot de passe optionnel | Compte, membership, rattachement client | Endpoint externe/acceptation |
| `/api/establishments/{id}/members/` | GET/POST | establishments | `manage_staff` sur l’établissement | Email, rôle | Membership paginée ou créée | `/users` |
| `/api/establishments/{id}/members/{member_id}/` | GET/PATCH/DELETE | establishments | Gestion de membership autorisée | Rôle, `is_active` | Membership | Fiche utilisateur |
| `/api/establishments/{id}/invitations/` | GET/POST | establishments | `manage_staff` | Email, prénom, nom, rôle | Invitation paginée ou créée | `/users` |
| `/api/establishments/{id}/invitations/{id}/revoke/` | POST | establishments | `manage_staff` | Corps `{}` | Message | Bouton Révoquer |

### 2.2 Création directe

**État : absent.**

Il n’existe pas d’action backend `POST /api/accounts/` ni de création directe avec mot de passe depuis l’administration. `AccountViewSet` autorise uniquement la liste, le détail et le PATCH.

Les comptes sont créés soit :

- par l’initialisation propriétaire ;
- par l’acceptation d’une invitation ;
- par les mécanismes Django existants.

Depuis `/users`, aucun mot de passe n’est demandé ni créé directement. Cela respecte la sécurité actuelle, mais le parcours administratif complet dépend entièrement de l’invitation.

Fichiers concernés :

- backend : [views.py](/home/elite/projects/gym-pilote/backend/accounts/views.py), [serializers.py](/home/elite/projects/gym-pilote/backend/accounts/serializers.py), [auth_views.py](/home/elite/projects/gym-pilote/backend/accounts/auth_views.py), [models.py](/home/elite/projects/gym-pilote/backend/accounts/models.py)
- frontend : [users-page.tsx](/home/elite/projects/gym-pilote/frontend/src/features/users/users-page.tsx), [settings-api.ts](/home/elite/projects/gym-pilote/frontend/src/lib/settings-api.ts)

### 2.3 Invitation par e-mail

**État : opérationnel pour la création, partiel pour la gestion complète.**

Le service [services.py](/home/elite/projects/gym-pilote/backend/establishments/services.py) :

- expire les invitations ouvertes antérieures pour le même email ;
- génère un token aléatoire ;
- conserve uniquement son hash SHA-256 ;
- crée une expiration de sept jours ;
- envoie un email via `send_security_email`.

Le service [email.py](/home/elite/projects/gym-pilote/backend/accounts/email.py) utilise `django.core.mail.send_mail`. Le backend email peut être SMTP ou console selon l’environnement.

Le frontend affiche la création comme réussie après la réponse HTTP. Cette réponse confirme que Django a créé l’invitation et a tenté l’envoi, mais ne présente pas de journal de livraison externe. L’expiration est calculée côté frontend toutes les minutes.

Manques :

- aucun renvoi dans l’API ;
- aucun bouton renvoyer ;
- aucune journalisation spécifique « invitation envoyée, reçue, ouverte » ;
- aucune API pour identifier précisément un échec de livraison déjà connu ;
- pas de gestion email via l’outbox notification.

### 2.4 Acceptation

**État : opérationnel.**

L’acceptation dans [auth_views.py](/home/elite/projects/gym-pilote/backend/accounts/auth_views.py) vérifie :

- l’existence du token hash ;
- l’acceptation/révocation antérieure ;
- l’expiration ;
- l’email du compte existant ;
- la correspondance du compte connecté ;
- le mot de passe pour un nouveau compte ;
- les validateurs Django ;
- l’unicité de la membership.

Elle crée ou réutilise le compte puis crée la membership avec le rôle invité.

Risque restant : aucune page Frontend dédiée n’a été trouvée dans ce périmètre pour accepter une invitation.

### 2.5 Rôles et memberships

**État : opérationnel côté backend.**

Les rôles sont des groupes Django. Ils sont associés à chaque `EstablishmentMembership`, pas globalement à l’utilisateur.

Un utilisateur peut avoir plusieurs memberships dans plusieurs établissements. Les rôles disponibles sont :

- owner ;
- admin ;
- manager ;
- receptionnist ;
- cashier ;
- accountant ;
- coach ;
- client.

Les fonctions [permissions.py](/home/elite/projects/gym-pilote/backend/accounts/permissions.py) appliquent `can_assign_role()` et `can_manage_membership()`. Elles empêchent notamment un manager d’attribuer un rôle administrateur.

Frontend `/users` permet :

- la création d’une membership ;
- le changement de rôle ;
- la désactivation d’une membership ;
- l’affectation à plusieurs établissements.

Permissions backend encore déterminantes lors de chaque appel.

### 2.6 Activation et désactivation

**État : opérationnel.**

La désactivation globale utilise `/api/accounts/{id}/deactivate/`.

Elle :

- conserve le compte ;
- conserve les relations ;
- empêche les fonctionnalités normalement liées à `is_active=false`.

La désactivation de membership utilise PATCH/DELETE sur le membership. Le DELETE ne supprime pas l’objet, il passe `is_active=false`.

Risque :

- aucune confirmation de désactivation globale côté backend n’empêche la désactivation du propriétaire si les règles Django le permettent ;
- les tests doivent confirmer qu’un compte propriétaire ne peut pas être désactivé par un autre acteur.

### 2.7 Historique des actions importantes

**État : partiel selon le domaine.**

Des journaux existent pour :

- abonnements : `SubscriptionEvent` ;
- paiements : `FinancialAuditEvent` ;
- présences : modèles d’audit ;
- entraînement : audit/événements/corrections ;
- ventes : audit selon le modèle existant ;
- invitations : `StaffInvitation` avec création, acceptation et révocation ;
- memberships : aucun historique métier dédié dans le modèle, seule la valeur active est conservée ;
- comptes : dates `created_at`, `updated_at`, `last_login`, sans journal détaillé des modifications.

Un historique global des actions utilisateur pour les rôles, modifications, invitations, désactivations ou accès reste absent.

---

## 3. Établissements

### 3.1 Création et modification

**État : opérationnel.**

Routes principales :

- `GET /api/establishments/`
- `GET /api/establishments/{id}/`
- `POST /api/establishments/?organization_id={uuid}`
- `PATCH /api/establishments/{id}/`
- `GET/PATCH /api/establishments/{id}/settings/`
- `POST /api/establishments/{id}/activate/`
- `POST /api/establishments/{id}/deactivate/`

La création exige que l’organisation appartienne au propriétaire via `_get_owned_organization`.

Le modèle [models.py](/home/elite/projects/gym-pilote/backend/establishments/models.py) protège :

- l’unicité code par organisation ;
- l’unicité slug par organisation ;
- les relations organisationnelles ;
- l’activation/désactivation sans suppression physique.

Frontend :

- [establishments-page.tsx](/home/elite/projects/gym-pilote/frontend/src/features/establishments/establishments-page.tsx) ;
- [settings-pages.tsx](/home/elite/projects/gym-pilote/frontend/src/features/settings/settings-pages.tsx).

### 3.2 Branding

**État : opérationnel.**

Chaque établissement possède son propre `EstablishmentSettings`.

Validation backend :

- couleurs `#RRGGBB`;
- logos PNG/JPEG/WEBP ;
- 2 Mo maximum ;
- 2048×2048 maximum ;
- ancien fichier supprimé après commit ;
- favicon/utilitaire Next non concerné.

Le branding ne traverse pas les établissements.

### 3.3 Devise et fuseau

**État : opérationnel pour les paramètres courants.**

Les six devises sont limitées par `CURRENCY_CHOICES` :

- XOF ;
- XAF ;
- EUR ;
- USD ;
- GHS ;
- NGN.

Le fuseau est validé avec `zoneinfo`.

La devise ne modifie pas les anciennes transactions. Les paiements exigent la devise opérationnelle de l’établissement, les tarifs vérifient cette même devise.

### 3.4 Sélecteur actif

**État : opérationnel avec limite persistante.**

Le sélecteur utilise `/api/auth/active-establishment/`.

Backend :

- vérifie l’organisation possédée ou une membership active ;
- exige un établissement actif ;
- exige une organisation active ;
- écrit l’UUID dans `request.session["active_establishment_id"]`.

Frontend :

- [establishment-switcher.tsx](/home/elite/projects/gym-pilote/frontend/src/components/establishment-switcher.tsx) ;
- [use-session.ts](/home/elite/projects/gym-pilote/frontend/src/hooks/use-session.ts).

### 3.5 Préférence personnelle d’établissement

**État : absent.**

La préférence n’est pas persistée dans `User`, `EstablishmentMembership` ou `NotificationPreference`.

À chaque nouvelle session :

- aucune préférence utilisateur n’est chargée ;
- seul le contexte éventuel de la session courante existe ;
- l’utilisateur peut recevoir une page sans établissement actif si son établissement précédent devient inaccessible.

### Architecture recommandée pour la préférence par défaut

Ajouter une préférence utilisateur indépendante de l’établissement, par exemple sur un nouveau modèle `UserPreference` :

- `user` relation OneToOne ;
- `default_establishment` ForeignKey nullable ;
- `language` champ limité `fr/en` ;
- `display_currency` champ limité aux devises autorisées.

À la connexion, après authentification :

1. lire la préférence serveur ;
2. vérifier que l’établissement reste actif ;
3. vérifier que l’organisation reste active ;
4. vérifier que l’utilisateur est propriétaire ou possède une membership active ;
5. sélectionner cet établissement ;
6. sinon sélectionner le premier établissement accessible ;
7. sinon définir `active_establishment_id=null`.

Ne jamais lire une préférence frontend comme source d’autorité. Chaque sélection finale doit repasser par une vue backend validant les accès.

### 3.6 Établissement devenu inaccessible

**État : risque partiel.**

`/api/auth/me/` ne retourne que les memberships actives sur les établissements actifs. Le session `active_establishment_id` n’est pas filtré dans cette réponse.

Si l’établissement est désactivé ou la membership désactivée :

- les nouveaux endpoints de contexte doivent rejeter la sélection ;
- l’ancien identifiant peut rester dans la session jusqu’à une nouvelle sélection ou déconnexion ;
- le frontend peut afficher un contexte obsolète sans nettoyage explicite dans tous les modules.

---

## 4. Système de notifications

### 4.1 Modèles

Backend [models.py](/home/elite/projects/gym-pilote/backend/notifications/models.py) :

- `Notification` : notification interne de destinataire ;
- `NotificationPreference` : canal utilisateur activé/désactivé ;
- `ExternalProvider` : fournisseur par organisation ;
- `MessageTemplate` : modèle par organisation/canal/code ;
- `NotificationDelivery` : outbox de livraison externe.

Les principales limites sont :

- aucun lien obligatoire entre `NotificationDelivery` et une notification interne ;
- aucune relation établissement dans les modèles principaux ;
- aucune stratégie établissement/catégorie/dossier événement dans `NotificationPreference` ;
- aucun modèle de configuration langage/template au niveau établissement ;
- aucun modèle d’abonnement à un événement.

### 4.2 Stockage interne

**État : opérationnel.**

La lecture est filtrée sur `recipient=request.user`.

Le marquage lu et marqué plusieurs sont isolés par le queryset du compte.

Création administrative :

- contrôlée par `manage_notifications`;
- le destinataire doit appartenir à l’organisation ;
- déduplication via clé unique.

### 4.3 Worker et reprises

**État : partiel mais réel.**

[process_notifications.py](/home/elite/projects/gym-pilote/backend/notifications/management/commands/process_notifications.py) :

- traite les livraisons PENDING/FAILED ;
- récupère les blocs expirés en PROCESSING ;
- limite les tentatives ;
- calcule les reprises 5 à 60 minutes ;
- peut fonctionner une fois ou en boucle ;
- utilise `select_for_update(skip_locked=True)`.

[services.py](/home/elite/projects/gym-pilote/backend/notifications/services.py) :

- marque PROCESSING ;
- incrémente les tentatives ;
- appelle l’adaptateur ;
- conserve les erreurs ;
- conserve la référence fournisseur ;
- conserve les timestamps.

Aucun scheduler Django ou service Windows n’a été trouvé pour démarrer automatiquement `process_notifications --loop`.

### 4.4 Adaptateurs externes

| Canal | Implémentation | Configuration | Interface |
|---|---|---|---|
| Simulation/local/console | Référence fictive locale | `adapter` | Lecture partielle |
| SMS Twilio | API REST Twilio | Secrets via variables d’environnement | Aucune |
| WhatsApp Cloud | API Meta | Secrets via variables d’environnement | Aucune |
| E-mail | Django SMTP pour les invitations | Variables `.env` | Aucune dans l’interface |

L’outbox ne contient pas d’adaptateur email utilisable par `process_notification_delivery`.

### 4.5 Secrets

**État : sécuritaire mais limité.**

Les identifiants Twilio/WhatsApp sont dans des variables d’environnement, non dans `ExternalProvider.configuration`.

Le serializer rejette les clés contenant token, secret, password, apikey, authorization ou credential.

Le frontend reçoit uniquement les métadonnées du fournisseur, pas sa configuration write-only.

Risque :

- aucune interface n’expose les assistants demandés ;
- l’administrateur ne peut pas saisir ni tester les secrets depuis GymPilote ;
- les coûts Twilio/Meta ne sont pas connus du logiciel et sont payants selon les plans fournisseurs.

### 4.6 Relais métier

**État : absent.**

Les seules créations internes trouvées sont dans :

- les vues notifications ;
- le portail client ;
- la création d’invitation.

Les événements suivants ne sont pas reliés à des notifications automatiques :

- invitation créée ;
- invitation acceptée ;
- compte créé ;
- abonnement bientôt expiré ;
- abonnement expiré ;
- paiement confirmé ;
- paiement en retard ;
- réservation confirmée ;
- réservation annulée ;
- rappel d’entraînement.

Les modèles sont présents, mais les services métier ne créent pas automatiquement `NotificationDelivery` ou `Notification`.

### 4.7 Hors connexion

**État : partiel.**

Une livraison créée reste PENDING/FAILED dans PostgreSQL et peut être reprise par le worker. Cela constitue une base d’outbox adaptée aux coupures réseau locales.

Il manque :

- création systématique des livraisons depuis les services métier ;
- conservation des erreurs réseau selon le fournisseur ;
- commande Windows ou scheduler démarré automatiquement ;
- reprise visible depuis l’interface ;
- compteur/état de santé du worker ;
- mécanisme de lecture des préférences utilisateur avant livraison ;
- paramètre établissement sur les canaux autorisés.

---

## 5. Langues

**État : absent.**

Constats :

- `LANGUAGE_CODE = "fr-fr"` côté Django ;
- `USE_I18N = True` ;
- uniquement quelques chaînes Django utilisant `gettext_lazy` ont été trouvées ;
- aucun dossier de traductions Django `.po/.mo` trouvé ;
- aucune dépendance i18n frontend ;
- aucun modèle de préférence linguistique ;
- aucun champ dans `User`;
- aucun sélecteur français/anglais ;
- toutes les pages utilisent principalement du texte français codé en dur.

Il ne suffit pas de changer `LANGUAGE_CODE`. Une application bilingue nécessite :

- un champ serveur `preferred_language`;
- des catalogues backend ;
- une bibliothèque i18n frontend ;
- des catalogues français/anglais ;
- une stratégie de rendu côté serveur ;
- des modèles de notification localisés ;
- des formats de date/heure/nombre selon la langue ;
- des tests de couverture des chaînes.

---

## 6. Devises

### 6.1 Inventaire financier

Les montants financiers sont stockés dans des champs `DecimalField`.

Exemples :

- abonnements : `original_amount`, `discount_amount`, `amount_due`, `currency` ;
- paiements : `amount`, `currency` ;
- tarifs : `amount`, `currency`;
- caisse : montants décimaux.

Les transactions exigent la devise opérationnelle de l’établissement.

Les anciennes transactions conservent leur `currency` et ne sont pas recalculées lors d’un changement des paramètres établissement.

### 6.2 Devise d’affichage

**État : absent.**

Il n’existe :

- aucun champ `display_currency` sur `User`;
- aucun taux de change ;
- aucun modèle de snapshot de taux ;
- aucune conversion historique ;
- aucun service de conversion.

Tout formatage frontend utilise actuellement la devise retournée par chaque transaction ou une logique locale.

### 6.3 Risques

À risque moyen tant qu’aucune conversion n’est ajoutée :

- ne jamais additionner des montants sans normaliser selon une politique explicite ;
- ne jamais utiliser les taux actuels pour réécrire une transaction passée ;
- conserver les taux utilisés lors de toute conversion future ;
- utiliser `Decimal`, jamais des calculs flottants ;
- distinguer clairement montant historique, devise origine et équivalent affiché ;
- éviter qu’une préférence personnelle affecte les contrôles et validations financières ;
- conserver la devise opérationnelle comme source des écritures.

---

## 7. Paramètres et permissions

### 7.1 Paramètres réellement persistés

Opérationnels :

- profil utilisateur ;
- mot de passe ;
- contexte établissement dans la session ;
- branding établissement ;
- couleurs établissement ;
- logo établissement ;
- devise/fuseau établissement ;
- coordonnées établissement ;
- préférences personnellement stockées par canal ;
- paramètres organisation.

Partiels ou sans effet métier confirmé :

- `allow_online_booking` est enregistré, mais son application dans une réservation externe doit être vérifiée dans le parcours réel ;
- préférences notifications utilisateur : elles sont enregistrées mais non appliquées par le worker ;
- identité des fournisseurs : lecture possible, mais aucune configuration/test métier depuis la page ;
- thème navigateur : persistance locale, pas serveur ;
- formats langue/nombre : affichage français seulement ;
- préférence établissement : non persistée.

### 7.2 Permissions frontend/backend

Les liens frontend utilisent les rôles/permissions du `/api/auth/me/`.

Cette protection est seulement UX :

- les vues Django restent les contrôles déterminants ;
- les querysets sont scopés ;
- les actions d’activation, membership, invitations et établissements utilisent les permissions backend.

Pas de contournement identifié permettant au frontend de modifier directement une organisation étrangère.

### 7.3 Risques

- utilisateur personnel avec plusieurs rôles : le frontend agrège les rôles mais ne doit jamais utiliser cette agrégation pour autoriser une action sensible ;
- `/users` charge les memberships de tous les établissements visibles, avec plusieurs appels paginés ;
- les filtres utilisateurs sont frontend sur les résultats chargés ;
- aucune API dédiée ne fournit un résumé des memberships d’un compte ;
- désactivation du dernier établissement opérationnel : aucune règle métier backend spécifique n’a été trouvée ;
- désactivation globale du propriétaire : risque à confirmer avec des tests de permissions.

---

## 8. Architecture cible recommandée

### 8.1 Utilisateurs

1. Conserver les invitations comme mécanisme principal.
2. Ajouter un endpoint de renvoi d’invitation.
3. Ajouter une table d’audit compte/membership/invitation.
4. Ajouter un résumé paginé des utilisateurs avec memberships incluses.
5. Conserver l’activation/désactivation globale sans suppression.
6. Conserver les memberships par établissement comme source des rôles.

### 8.2 Établissements

1. Ajouter une préférence personnelle `default_establishment`.
2. Ajouter un nettoyage à la connexion si le contexte préféré est inaccessible.
3. Conserver `EstablishmentSettings.currency` comme devise opérationnelle.
4. Empêcher la désactivation du dernier établissement opérationnel si nécessaire après règle métier validée.

### 8.3 Notifications

Architecture recommandée :

- conserver `Notification` pour les notifications internes ;
- conserver `NotificationDelivery` comme outbox ;
- ajouter une relation établissement à l’événement/livraison ;
- ajouter des préférences utilisateur par canal et établissement ;
- ajouter des règles d’événement/catégorie ;
- ajouter des templates bilingues ;
- ajouter une configuration fournisseur sécurisée côté serveur ;
- ajouter des opérations de test et de statut ;
- démarrer le worker avec le déploiement Windows ;
- reprendre les livraisons sur retour réseau ;
- ajouter des tâches métier appelant un service central de notification.

Interface recommandée :

- liste des fournisseurs ;
- assistant Email/SMS/WhatsApp ;
- champs simples sans détails techniques inutiles ;
- test de connexion ;
- test d’envoi ;
- secrets masqués ;
- statut de livraison ;
- templates français/anglais ;
- variables dynamiques ;
- règles par établissement ;
- événements activables.

### 8.4 Langues

- utiliser un champ préférence serveur ;
- utiliser une bibliothèque i18n frontend ;
- créer des catalogues français/anglais ;
- traduire les libellés backend visibles ;
- transmettre la locale aux templates externes ;
- conserver le français comme défaut.

### 8.5 Devises

- conserver la devise établissement ;
- ajouter une préférence utilisateur `display_currency` ;
- ajouter des taux de change avec date et devise source/cible ;
- conserver les snapshots des taux utilisés ;
- afficher les équivalents uniquement comme données dérivées ;
- jamais modifier `amount` ou `currency` historiques.

---

## 9. Plan de développement recommandé

### Phase A — Modèle utilisateur, préférences et audit

- préférence établissement ;
- préférence langue ;
- préférence devise d’affichage ;
- audit des invitations/memberships/comptes ;
- renvoi d’invitation ;
- résumé paginé des utilisateurs.

### Phase B — Configuration notification

- paramètres fournisseur sécurisés ;
- tests de connexion ;
- test d’envoi ;
- interface fournisseur ;
- permissions owner/admin.

### Phase C — Templates et événements

- templates bilingues ;
- variables dynamiques ;
- événements métier ;
- préférences utilisateur/établissement ;
- livraison différée.

### Phase D — Worker opérationnel

- démarrage automatique ;
- reprise réseau ;
- supervision ;
- retry/interface ;
- santé des livraisons.

### Phase E — Internationalisation

- i18n frontend ;
- traductions navigation/formulaires/tableaux ;
- i18n backend visible ;
- templates français/anglais.

### Phase F — Devise d’affichage

- modèle de taux ;
- snapshots ;
- conversion opt-in ;
- rapports compatibles ;
- tests de précision.

### Dépendances

- l’audit utilisateur précède les notifications d’événements compte/invitation ;
- les fournisseurs précèdent les templates et tests externes ;
- les templates précèdent les événements ;
- les préférences utilisateur précèdent la personnalisation ;
- la devise d’affichage dépend des taux historiques ;
- la langue dépend des catalogues avant traduction des modèles de notification.

---

## 10. Coûts externes

Fournisseurs potentiellement payants :

- Twilio SMS : coûts par message/pays, validation du numéro expéditeur ;
- WhatsApp Cloud API : coûts Meta selon la politique tarifaire et les catégories de templates ;
- fournisseurs e-mail transactionnels : tarifs possibles selon volume ;
- SMS locaux ou WhatsApp Business supplémentaires : négociation directe possible.

Les adaptations `console`, `local` et `simulation` sont gratuites mais ne prouvent pas l’envoi réel.

---

## 11. Bilan final

### Bilan de l’existant

1. Les utilisateurs disposent d’un workflow d’invitation réel avec email, expiration et acceptation.
2. Les rôles sont correctement liés aux établissements.
3. Les établissements disposent d’une gestion complète des paramètres essentiels.
4. Les notifications internes sont stockées et marquées lues.
5. Une outbox externe existe pour SMS, WhatsApp et simulation.
6. Les montants financiers utilisent `DecimalField` et les devises historiques sont conservées.

### Problèmes prioritaires

1. Aucun renvoi d’invitation ni page dédiée d’acceptation trouvée.
2. Aucun résumé paginé backend des utilisateurs avec leurs memberships.
3. Aucun historique global des changements de compte/membership.
4. Aucun établissement par défaut utilisateur.
5. Aucun relais métier automatique vers les notifications.
6. Aucun scheduler Windows vérifié pour le worker.
7. Aucun modèle email externe dans l’outbox.
8. Aucun i18n réel.
9. Aucun affichage de devise alternatif ni taux de change.

### Risques de sécurité et de cohérence

1. Le frontend ne doit jamais devenir la source des permissions.
2. Les identifiants fournisseur doivent rester hors du frontend.
3. Toute préférence établissement/devise/langue doit être validée côté backend.
4. Toute livrable externalisée doit conserver son outbox et ses reprises locales.
5. Toute future conversion doit conserver les montants et taux historiques.

### Prochain développement

Ne poursuivre qu’après validation de ce rapport. Les trois priorités fonctionnelles sont :

1. compléter le cycle des invitations ;
2. ajouter les préférences utilisateur et l’établissement par défaut ;
3. relier les événements métier à une outbox configurable.
