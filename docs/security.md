# Sécurité — comptes et autorisations

- Les comptes utilisent le modèle personnalisé `accounts.User`, une adresse
  e-mail unique et une clé primaire UUID.
- L'authentification est basée sur les sessions Django. Les cookies de session
  et CSRF sont HttpOnly, SameSite=Lax et Secure hors mode DEBUG.
- Le jeton CSRF est récupéré depuis `GET /api/auth/csrf/`; le login renouvelle
  ce jeton et le renvoie dans sa réponse.
- Les mots de passe sont stockés avec les mécanismes Django, validés par les
  validateurs configurés et ne figurent jamais dans l'API.
- Les demandes de réinitialisation ne révèlent pas si une adresse est inscrite.
  Les liens utilisent le générateur de jetons Django, à usage limité.
- Les invitations sont aléatoires, expirent après sept jours, sont à usage
  unique et leur empreinte seulement est persistée.
- Les permissions d'établissement consultent l'affectation active et les
  permissions du groupe de rôle. Les listes et détails sont filtrés côté
  serveur; connaître un UUID ne permet pas de franchir une frontière
  d'établissement ou d'organisation.
- En production (`DEBUG=False`), le processus refuse une clé Django absente,
  placeholder ou de moins de 50 caractères. Le contrôle `check --deploy` doit
  aussi être exécuté avec la configuration HTTPS réelle; les avertissements
  HSTS dépendent du domaine et de la topologie du reverse proxy.
- Un employé ne reçoit jamais les permissions du groupe de rôle comme
  permissions globales Django. Le groupe est évalué dans le contexte de son
  affectation.
- Les rôles `ADMIN` et `MANAGER` ne peuvent pas modifier le propriétaire ni
  attribuer un rôle d'autorité égale ou supérieure.
- Les affectations sont révoquées en les désactivant, sans effacer leur
  historique.

## E-mail sortant

Le SMTP peut être configuré depuis Paramètres → Notifications et est partagé
par organisation. Son mot de passe est chiffré avec Fernet, avec une clé dérivée
de `SECRET_KEY`. Sauvegarder la base PostgreSQL et la même `SECRET_KEY` ensemble;
changer cette clé sans rotation préalable rend les identifiants enregistrés
illisibles. Le backend SMTP fourni par Django et les variables `EMAIL_*` restent
un repli de compatibilité lorsque l'organisation n'a pas de fournisseur SMTP
administré dans l'application. Ne jamais placer de secrets dans
`.env.example`. Sans SMTP opérationnel, les envois échouent explicitement avec
une réponse de service indisponible.

## Rôles et permissions

Les groupes standard manquants sont créés après les migrations. La commande
`python manage.py seed_roles` synchronise explicitement leurs permissions par
défaut. Cette synchronisation ne donne pas les groupes aux utilisateurs; la
relation à un groupe passe par l'affectation à un établissement. Les permissions
de groupes peuvent être étendues dans l'administration Django; relancer
`seed_roles` réapplique les permissions par défaut.

Les endpoints de connexion limitent les appels anonymes à 30 par heure; la
réinitialisation et l'acceptation des invitations configurent aussi les limites
DRF anonymes et authentifiées. Les rates DRF génériques ne sont pas activés
globalement, afin qu'une limite commune ne bloque pas les utilisateurs d'un
même réseau local. Les rapports financiers, ventes, présence et entraînement,
ainsi que les exports financiers, utilisent un `ScopedRateThrottle` de
`300/hour` par utilisateur authentifié. Recherche client et recherche de
membres restent bornées par pagination ou limite de résultats.

Le throttling DRF repose sur le cache configuré par Django et n'est pas une
défense distribuée. Le reverse proxy doit compléter cette limite par des
quotas de connexion, de débit et de taille des corps HTTP, notamment sur
l'authentification, les téléversements, les exports et les appels provenant
d'une même adresse IP. La limite par utilisateur ne pénalise pas les personnes
qui partagent une IP, mais un cache local multi-processus ne partage pas ses
compteurs entre workers.

## Configuration de production

Le démarrage avec `DEBUG=False` exige une `SECRET_KEY` d'au moins 50 caractères
avec une diversité suffisante, une liste `ALLOWED_HOSTS` explicite sans `*`, et
soit `SECURE_SSL_REDIRECT=True`, soit `TRUST_X_FORWARDED_PROTO=True` si le
reverse proxy de confiance termine TLS et transmet `X-Forwarded-Proto: https`.
Dans ce dernier cas, le proxy doit supprimer toute valeur entrante fournie par
le client et écrire lui-même cet en-tête. Les cookies de session et CSRF sont
Secure en production; le cookie de session est HttpOnly. Le cookie CSRF est
HttpOnly également, et l'endpoint CSRF fournit le token dans le JSON au client
autorisé.

`CSRF_TRUSTED_ORIGINS` doit contenir les origines HTTPS réellement utilisées.
La production même origine ne nécessite pas CORS; aucun middleware CORS n'est
activé. `SECURE_CONTENT_TYPE_NOSNIFF` et `X_FRAME_OPTIONS=DENY` sont activés.
Configurer HSTS après vérification que tout le domaine ne sert que HTTPS :
`SECURE_HSTS_SECONDS`, puis `SECURE_HSTS_INCLUDE_SUBDOMAINS` et
`SECURE_HSTS_PRELOAD` seulement si tous les sous-domaines et le domaine sont
prêts. Le code ne force pas ces choix de domaine.

Au contrôle du 7 décembre 2026, `manage.py check --deploy` en configuration
locale de développement émet les avertissements W004 (HSTS non activé), W008
(redirection HTTPS non activée), W009 (clé de développement), W012 (cookie de
session non Secure), W016 (cookie CSRF non Secure) et W018 (`DEBUG=True`). Ils
ne sont pas masqués. Cette sortie ne valide pas une instance de production:
relancer la commande avec l'environnement de déploiement et les paramètres du
reverse proxy effectivement configurés. Le proxy doit terminer TLS, imposer
HTTPS et fournir les en-têtes transférés de manière fiable.

Générer une clé au moment du déploiement, sans la placer dans le dépôt :

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Conserver le résultat dans le gestionnaire de secrets ou le fichier `.env`
local protégé. Ne jamais le copier dans `.env.example`, les journaux ou les
tickets. Le serveur/reverse proxy doit aussi imposer HTTPS, des limites de
requêtes distribuées et la taille maximale des corps HTTP; `manage.py check
--deploy` ne vérifie pas ces réglages externes.

## Dossiers clients

- Un dossier client appartient à une seule organisation; son code est aléatoire
  et soumis à une contrainte unique `(organisation, code)`.
- Les associations client/établissement sont uniques et validées pour garantir
  que les deux entités appartiennent à la même organisation. La révocation
  désactive l'association au lieu de l'effacer.
- Les querysets et permissions utilisent le propriétaire de l'organisation
  ou les affectations actives et permissions du rôle pour l'établissement.
  Les UUID fournis par le client ne contournent pas cette portée.
- Les permissions client sont `view_client`, `add_client`, `change_client`,
  `archive_client`, `change_client_status`, `change_archived_client`,
  `manage_emergency_contacts`, `manage_client_establishments` et
  `view_sensitive_client_data`. Le rôle `CLIENT` ne reçoit pas les permissions
  de gestion.
- Les notes internes sont retirées des réponses si l'utilisateur n'a pas la
  permission correspondante; leur envoi non autorisé est rejeté.
- Les contacts d'urgence sont visibles uniquement aux utilisateurs autorisés à
  les gérer. Une contrainte de base garantit au plus un contact principal par
  dossier.
- Les photos acceptées sont JPEG, PNG ou WebP, au plus 5 Mo et 20 mégapixels.
  Les chemins utilisent un UUID et le format détecté par Pillow; les chemins de
  stockage du serveur ne sont jamais retournés par l'API.
- La détection des doublons ne renvoie que les dossiers accessibles. Si un
  dossier similaire est hors du périmètre, seule une alerte générique est
  retournée; aucune fusion automatique n'a lieu.
