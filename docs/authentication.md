# Authentification et flux frontend

GymPilote utilise les sessions Django et les cookies de même origine. Aucun
jeton de session ne doit être copié dans le stockage du navigateur.

## Flux navigateur

1. `GET /api/auth/csrf/` reçoit le cookie CSRF et retourne `csrfToken`.
2. `POST /api/auth/login/` reçoit `{ "email": "...", "password": "..." }`,
   avec `X-CSRFToken` et le cookie CSRF. Django renouvelle l'identifiant de
   session à la connexion. Le cookie `sessionid` est HttpOnly.
3. Envoyer les cookies automatiquement (`credentials: "same-origin"`) et
   `X-CSRFToken` sur POST, PUT, PATCH et DELETE. Le token peut être gardé en
   mémoire par l'interface, jamais dans `localStorage`.
4. `GET /api/auth/me/` retourne le profil et les établissements/rôles actifs.
   L'établissement actif retourné par cette route est une indication de session;
   chaque endpoint doit valider son établissement depuis les données serveur.
5. `POST /api/auth/active-establishment/` reçoit
   `{ "establishment_id": "<uuid>" }`, vérifie l'appartenance ou le rôle de
   propriétaire côté serveur et enregistre ce contexte dans la session.
   L'identifiant choisi ne remplace jamais les contrôles d'accès des API métier.
6. `POST /api/auth/logout/` invalide la session; les appels privés suivants sont
   refusés. Une nouvelle connexion nécessite un nouveau flux CSRF.

Exemple de requête authentifiée modificatrice :

```http
PATCH /api/auth/me/ HTTP/1.1
Content-Type: application/json
X-CSRFToken: <csrfToken>
Cookie: sessionid=<cookie>; csrftoken=<cookie>

{"first_name":"Awa"}
```

Les erreurs de validation utilisent le code HTTP `400` et des champs nommés.
Une session manquante ou expirée est refusée (`403` avec SessionAuthentication
DRF); une violation CSRF reçoit également `403`. Le détail d'erreur peut varier
selon l'authentification effective.

## Cookies et environnements

Les cookies sont `HttpOnly`, `SameSite=Lax`; `Secure` est activé lorsque
`DEBUG=False`. La durée de session est de 12 heures et la session survit à la
fermeture du navigateur. La rotation de session est faite par Django à la
connexion. Les comptes inactifs ne peuvent pas se réauthentifier.

Le déploiement doit fournir un `SECRET_KEY` secret d'au moins 50 caractères;
le démarrage avec `DEBUG=False` refuse une valeur absente, placeholder ou trop
faible. HTTPS doit être terminé par
le reverse proxy; activer `SECURE_SSL_REDIRECT=True` et les paramètres HSTS
uniquement lorsque HTTPS est opérationnel. `TRUST_X_FORWARDED_PROTO=True` est
réservé à un proxy maîtrisé qui supprime les en-têtes entrants et pose lui-même
`X-Forwarded-Proto`. Les valeurs de développement ne configurent pas CORS.
La production de même origine n'a pas besoin de CORS; un frontend de
développement séparé doit passer par un proxy local, ou recevoir ultérieurement
une allowlist CORS explicite (aucune origine globale n'est autorisée).

## Récupération du contexte

`GET /api/auth/me/` conserve les champs du profil et ajoute `organizations`,
`establishments`, `roles`, `permissions` et `active_establishment_id`. Les
permissions sont destinées à adapter l'interface. Le serveur reste l'autorité
et vérifie chaque appel. Les secrets et mots de passe ne sont jamais retournés.

## Première installation

1. Démarrer PostgreSQL et appliquer les migrations Django (`python manage.py
   migrate`). Les rôles Django sont créés par les signaux `post_migrate`.
2. Démarrer le backend et ouvrir `http://localhost:3000/first-install` (ou le
   nom/IP local utilisé par Next.js).
3. Saisir le nom complet, l’e-mail, un mot de passe et sa confirmation, puis le
   nom de l’organisation et de la première salle. Le mot de passe est contrôlé
   par les validateurs Django; aucun mot de passe initial n’est fourni par le
   logiciel.
4. Le backend crée l’utilisateur, l’organisation, leurs paramètres et le
   premier établissement dans une transaction PostgreSQL, puis ouvre une
   session Django et sélectionne cet établissement. Le navigateur est envoyé
   au tableau de bord.
5. Pour les connexions suivantes, utiliser l’e-mail et le mot de passe saisis
   sur `/login`.

`GET /api/auth/initial-setup/status/` indique uniquement si une organisation
propriétaire existe. `POST /api/auth/initial-setup/` est CSRF-protégé, limité
par le throttle anonyme et sérialise les demandes avec un verrou transactionnel
PostgreSQL. La première demande valide crée le propriétaire; toute demande
suivante reçoit HTTP 409. L’API ignore les rôles, permissions, identifiants
d’organisation et privilèges arbitraires envoyés par le navigateur. Quand
l’installation est configurée, `/first-install` redirige vers `/login` et le
formulaire n’est pas rendu.
