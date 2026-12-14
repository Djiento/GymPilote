# Phase 1 — Utilisateurs, invitations et préférences personnelles

## Parcours de création

Un administrateur autorisé utilise `POST /api/accounts/create/` avec :

- email ;
- prénom ;
- nom ;
- téléphone ;
- état actif ;
- affectations `{ establishment_id, role }`.

Le backend vérifie :

- l’unicité de l’e-mail ;
- au moins une affectation ;
- que chaque établissement est actif, visible et appartenant à une organisation autorisée ;
- que le rôle peut être attribué par `can_assign_role()`.

Le compte est créé avec un mot de passe Django inutilisable. Chaque affectation crée une `EstablishmentMembership`. Chaque compte actif reçoit une invitation réelle par le service e-mail déjà existant.

Le lien d’invitation permet au nouvel utilisateur de définir son propre mot de passe. Aucun mot de passe partagé n’est généré ou exposé.

Un utilisateur désactivé à la création n’est pas invité. Ses invitations peuvent être envoyées après activation par une opération ultérieure.

## Invitations

Les invitations utilisent `StaffInvitation` et restent limitées à :

- `POST /api/establishments/{id}/invitations/` ;
- `POST /api/establishments/{id}/invitations/{invitation_id}/revoke/` ;
- `POST /api/establishments/{id}/invitations/{invitation_id}/resend/` ;
- `POST /api/auth/accept-invitation/`.

Le renvoi invalide les invitations ouvertes précédentes pour l’e-mail sur l’établissement et crée un nouveau token de sept jours.

Le backend conserve uniquement le hash du token. L’ancien lien échoue après révocation ou remplacement.

Les statuts exposés sont :

- `PENDING` ;
- `ACCEPTED` ;
- `REVOKED` ;
- `EXPIRED`.

La page d’acceptation `/accept-invitation?token=...` demande un mot de passe et appelle l’endpoint d’acceptation.

## Affectations et rôles

Les rôles restent associés à `EstablishmentMembership`, pas globalement au compte.

Les opérations disponibles sont :

- ajout : `POST /api/establishments/{id}/members/` ;
- modification : `PATCH /api/establishments/{id}/members/{member_id}/` ;
- retrait : `DELETE /api/establishments/{id}/members/{member_id}/`.

Les endpoints vérifient les permissions `manage_staff`, les rangs de rôles et les appartenances organisationnelles.

La désactivation globale du compte reste différente du retrait d’une membership.

## Historique

Le modèle `UserActionEvent` conserve les opérations compte, invitation, membership et préférence.

Les actions enregistrées comprennent :

- création/modification/activation/désactivation du compte ;
- invitation envoyée, renvoyée, acceptée ou révoquée ;
- affectation ajoutée, modifiée ou retirée ;
- établissement par défaut modifié.

Chaque entrée conserve l’auteur, la cible, l’organisation, l’établissement pertinent, la date et un contexte JSON non sensible.

L’endpoint `GET /api/accounts/{id}/history/` est paginé et vérifie que l’auteur peut gérer ou consulter le compte concerné.

Les mots de passe et tokens ne sont jamais enregistrés.

## Préférence d’établissement par défaut

Le champ `User.default_establishment` est une relation serveur nullable.

Il est modifiable depuis `PATCH /api/accounts/{id}/` ou les paramètres personnels. Le queryset du serializer autorise uniquement les établissements accessibles au compte connecté.

À la connexion :

1. la préférence est vérifiée ;
2. si elle est valide, elle devient le contexte actif ;
3. sinon elle est effacée ;
4. un établissement accessible est sélectionné automatiquement ;
5. aucun établissement non autorisé n’est sélectionné.

Chaque réponse `/api/auth/me/` fournit `active_establishment_id` et `default_establishment_id`.

## API modifiées ou créées

- `POST /api/accounts/create/`
- `GET /api/accounts/{id}/history/`
- `PATCH /api/accounts/{id}/` inclut `default_establishment`
- `POST /api/establishments/{id}/invitations/{invitation_id}/resend/`
- `StaffInvitationSerializer.status`
- `/accept-invitation` Frontend

## Migration

La migration `accounts/0002_user_default_establishment_useractionevent.py` :

- ajoute une relation nullable vers `establishments.Establishment` ;
- crée `UserActionEvent`;
- ne supprime ni ne modifie les données historiques ;
- doit être appliquée manuellement par l’utilisateur selon son processus normal.

## Permissions

- les opérations sur comptes et memberships restent contrôlées côté Django ;
- les rôles ne sont jamais acceptés comme autorisation depuis le frontend ;
- les propriétés frontend masquent les contrôles pour l’UX mais ne remplacent pas les permissions backend ;
- la préférence d’établissement est une préférence, pas une permission.

## Limites

- aucun fournisseur e-mail avancé n’est configuré dans cette phase ;
- aucune livraison asynchrone ou historique de livraison email n’est ajoutée ;
- l’administrateur peut créer plusieurs invitations à partir d’adresses existantes selon les règles du service ;
- aucune fonctionnalité langue, devise d’affichage ou changement externe n’est ajoutée.
