# Phase 11.8 — Utilisateurs et établissements

## Architecture

La phase 11.8 finalise les modules d’administration Utilisateurs et Établissements sans remplacer les API Django existantes. Les deux modules utilisent React Query, les composants UI communs, les sessions Django, le CSRF et les permissions retournées par `/api/auth/me/`.

Les rôles restent associés aux memberships des établissements. Le frontend ne crée aucun rôle ni aucune permission locale.

## Routes Frontend

- `/users` : comptes visibles, recherche, filtres, fiche détaillée, activation/désactivation, invitations, rôles et memberships.
- `/establishments` : établissements visibles, création propriétaire, modification, régionalisation, activation/désactivation et choix du contexte actif.
- `/settings/establishments` : redirige vers `/establishments`.
- `/settings/branding` : branding du contexte actif.
- `/settings/regional` : devise et fuseau du contexte actif.

## Module Utilisateurs

La liste utilise `/api/accounts/`. Django limite déjà les utilisateurs au périmètre administrable.

La page récupère les établissements visibles puis leurs memberships et invitations avec les endpoints existants. Elle permet :

- la recherche par nom, email ou téléphone ;
- les filtres frontend par rôle, établissement et statut ;
- la consultation du téléphone, des dates et du statut ;
- la modification du prénom, du nom et du téléphone ;
- l’activation ou la désactivation globale du compte ;
- la création d’une invitation ;
- la révocation d’une invitation en attente ;
- l’affectation d’un compte existant à un établissement ;
- la modification ou la désactivation d’une membership.

Le backend reste seul responsable des règles de rang. Les rôles affichés sont ceux retournés par `/api/accounts/roles/` et les choix d’attribution excluent `OWNER`.

## Module Établissements

La liste utilise `/api/establishments/` et affiche les données retournées par le queryset Django.

Les propriétaires peuvent créer un établissement dans une organisation qu’ils possèdent avec `POST /api/establishments/?organization_id=<uuid>`.

La page permet :

- la recherche locale ;
- le filtrage actif/inactif ;
- la modification du nom et du code ;
- la modification des coordonnées et paramètres établis ;
- la devise opérationnelle ;
- le fuseau IANA ;
- les réservations en ligne ;
- l’activation/désactivation ;
- le choix de l’établissement actif.

Le branding détaillé reste dans `/settings/branding` et les paramètres régionaux dans `/settings/regional`; cela évite une deuxième implémentation parallèle.

## Audit des API

| API | Utilisée avant | Utilisée après | Commentaire |
|---|---:|---:|---|
| `GET /api/accounts/` | Non | Oui | Liste paginée, recherche backend et périmètre Django |
| `GET /api/accounts/{id}/` | Oui pour le compte courant | Oui | Fiche utilisateur |
| `PATCH /api/accounts/{id}/` | Oui pour le profil personnel | Oui | Prénom, nom et téléphone |
| `POST /api/accounts/{id}/activate/` | Non | Oui | Activation globale du compte |
| `POST /api/accounts/{id}/deactivate/` | Non | Oui | Désactivation globale conservant l’historique |
| `GET /api/accounts/roles/` | Non | Oui | Rôles métier existants |
| `GET /api/establishments/` | Oui | Oui | Liste paginée des établissements visibles |
| `POST /api/establishments/?organization_id=` | Non | Oui | Création propriétaire |
| `PATCH /api/establishments/{id}/` | Oui | Oui | Nom et code |
| `POST /api/establishments/{id}/activate/` | Oui | Oui | Réactivation |
| `POST /api/establishments/{id}/deactivate/` | Oui | Oui | Désactivation conservatrice |
| `GET/PATCH /api/establishments/{id}/settings/` | Oui | Oui | Coordonnées, région, branding et paramètres |
| `GET/POST /api/establishments/{id}/members/` | Non | Oui | Liste et création d’affectations |
| `GET/PATCH/DELETE /api/establishments/{id}/members/{id}/` | Non | Oui | Fiche, rôle, activation/désactivation de membership |
| `GET/POST /api/establishments/{id}/invitations/` | Non | Oui | Liste et création d’invitations |
| `POST /api/establishments/{id}/invitations/{id}/revoke/` | Non | Oui | Révocation |
| `POST /api/auth/active-establishment/` | Oui | Oui | Sélection du contexte actif |
| `POST /api/auth/accept-invitation/` | Oui | Réutilisé hors page | Acceptation du compte invité |

## Sécurité

- Aucun utilisateur ne peut lire ou gérer une organisation ou un établissement hors du queryset Django.
- Les actions sensibles restent protégées par les permissions backend `manage_users`, `manage_staff`, `manage_establishments` et les permissions de membership.
- Un rôle supérieur ne peut être attribué que si `can_assign_role()` l’autorise.
- Une désactivation de compte ne supprime aucune relation historique.
- Une désactivation de membership ne supprime pas la fiche ou les données historiques.
- Les invitations sont à durée limitée et révocables.
- Les couleurs, logos, devises et fuseaux restent propres à chaque établissement.
- Modifier la devise ne modifie aucune transaction historique.

## Limitations Backend

- `/api/accounts/` fournit une liste paginée et une recherche, sans filtres serveur dédiés par rôle, établissement ou statut; ces filtres sont appliqués aux résultats chargés dans les modules Frontend.
- `/api/accounts/{id}/` ne fournit pas directement le détail des memberships. Le frontend les agrège depuis les endpoints membership des établissements visibles.
- Aucun endpoint ne crée directement un mot de passe utilisateur; la création passe par l’invitation existante.
- Aucun endpoint ne liste/révoque toutes les sessions utilisateur.
- Aucun endpoint n’implique de suppression physique des établissements ou comptes.
- L’envoi d’invitation dépend du backend email configuré. La page indique la création réelle sans prétendre une livraison non vérifiée.

## Tests ajoutés ou modifiés

Les tests frontend de `settings-api.test.ts` peuvent couvrir les nouvelles routes de comptes, rôles, memberships, invitations et création d’établissement.

Les tests backend existants couvrent déjà la liste, l’isolation, l’activation/désactivation, les memberships, les rangs de rôles, les invitations, la révocation et les établissements.
