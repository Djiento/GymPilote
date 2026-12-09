# Référence des API

## Contrat disponible

Le backend publie le schéma OpenAPI 2.0 généré par `drf-yasg` :

- JSON: `/api/schema/`
- Swagger UI: `/api/docs/swagger/`
- ReDoc: `/api/docs/redoc/`

L’accès est contrôlé par `ApiDocumentationPermission`. Les routes et contrats
doivent être consultés dans le schéma et [l’audit normalisé](api-audit.md),
qui comptabilise 220 routes logiques et 309 opérations à la date de l’audit.
Les routes de la documentation ne garantissent pas que chaque action
personnalisée ait déjà un serializer explicitement décrit.

## Groupes fonctionnels

Les URL sont sous `/api/`, avec des sous-préfixes pour `/training/`,
`/inventory/`, `/sales/` et `/notifications/`.

| Groupe | Responsabilité |
|---|---|
| Authentification/comptes | Session, CSRF, profil courant, utilisateurs, rôles, invitations |
| Organisations/établissements | Propriétaire, sites, affectations et paramètres |
| Clients/abonnements | Dossiers, formules, souscriptions, pauses et historique |
| Finance | Paiements, remboursements, caisse, dépenses, reçus et rapports |
| Présences | Accès, événements, politiques et statistiques |
| Entraînement/nutrition | Coachs, programmes, séances, suivi et nutrition |
| Inventaire/ventes | Produits, achats, mouvements, transferts, inventaires et retours |
| Notifications | Notifications locales, fournisseurs et livraisons externes |

## Authentification et requêtes

L’authentification est par session Django. Pour un navigateur web, récupérer le
CSRF par `GET /api/auth/csrf/`, conserver le cookie de session, puis inclure
`X-CSRFToken` sur les écritures. Le backend demeure l’autorité sur rôles,
permissions et établissement actif. Les réponses utilisent les statuts HTTP
DRF/Django (validation généralement 400, permission refusée 403, objet hors
périmètre généralement 404). Avec `SessionAuthentication`, un accès anonyme
refusé peut être représenté en 403 plutôt qu’en 401; la vue et OpenAPI restent
déterminants.

La première installation utilise `GET /api/auth/initial-setup/status/` puis,
uniquement si aucune organisation propriétaire n’existe,
`POST /api/auth/initial-setup/`. Ce POST requiert le cookie CSRF et
`X-CSRFToken`; sa réponse `201` établit la session Django et retourne le jeton
CSRF renouvelé. Après l’installation, le POST retourne `409`.

Les listes sont paginées par défaut à 25 éléments. Les filtres, actions,
permissions et réponses varient par endpoint; ne pas extrapoler d’un module à
l’autre. Le throttle rapporte `300/hour` selon l’utilisateur authentifié; les
limites anonymes et d’authentification sont configurées par vue.

Voir [authentification](authentication.md), [sécurité](security.md),
[inventaire exhaustif](api-audit.md) et [schéma OpenAPI](openapi.md).
