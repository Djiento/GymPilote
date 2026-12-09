# Sécurité du déploiement

## Mesures à appliquer

### Secrets et configuration

Le backend charge `.env` depuis la racine projet en développement. La
configuration d’exemple contient uniquement des valeurs factices; `.env` est
ignoré par `.gitignore`. En production, définir `DEBUG=False`, une `SECRET_KEY`
aléatoire d’au moins 50 caractères avec diversité suffisante, `ALLOWED_HOSTS`
explicite sans wildcard, les origines CSRF exactes et les secrets des
fournisseurs seulement si activés. Ne pas recopier `.env.example` sans changer
les valeurs factices. Ne pas afficher ces secrets durant l’installation ou
dans le support.

Les variables Django DB (`DB_*`) et Compose (`POSTGRES_*`) sont distinctes et
doivent décrire le même serveur/base lorsqu’elles sont utilisées ensemble.
Le `.env.example` est un modèle de développement et ne remplace pas une
configuration de production gérée par ACL et sauvegardée chiffrée.

### Réseau et comptes de service

- PostgreSQL n’est lié qu’au loopback dans le Compose actuel. En cible Windows,
  garder l’écoute locale; aucun port 5432 WAN ni accès direct VPN.
- Pare-feu: HTTPS au proxy depuis les sous-réseaux autorisés; UDP WireGuard
  au central; refuser le reste par défaut.
- Comptes Windows de service non interactifs, privilèges minimaux, répertoires
  de code en lecture seule et `ProgramData` avec ACL nominatives.
- Limiter l’accès à `/admin/`, schéma OpenAPI, journaux et sauvegardes.
- Installer mises à jour de sécurité de Windows et PostgreSQL selon fenêtre
  validée et backup préalable.

### HTTPS, sessions et CSRF

Django configure cookies HttpOnly, SameSite=Lax, 12 heures de session et
Secure lorsque `DEBUG=False`; le cookie CSRF est également HttpOnly et le token
est remis par l’endpoint CSRF pour l’en-tête prévu. En production, seules les
origines CSRF exactes sont approuvées. La production doit utiliser HTTPS au
reverse proxy et transmettre `X-Forwarded-Proto` uniquement si le proxy de
confiance écrase l’en-tête fourni par le client. HSTS n’est pas activé par
défaut et doit être activé seulement après validation domaine/proxy.

Le projet ne configure pas CORS middleware; la production même origine doit
rester sans CORS ouvert. `check --deploy` doit être exécuté avec settings
réellement sécurisés, pas seulement sur le poste de développement.

### Comptes, fichiers et données

- Administrateur initial créé par un flux séparé et sécurisé, non par mot de
  passe encodé dans l’installateur.
- Accès à l’Admin restreint; désactiver comptes employés obsolètes et révoquer
  profils WireGuard perdus.
- Médias servis via route d’application/proxy, avec ACL NTFS et sauvegarde.
  Ne pas exposer le chemin système.
- Activer chiffrement BitLocker du serveur et supports amovibles si disponible;
  conserver clé de récupération hors machine.
- Les backups qui contiennent données personnelles ou secrets doivent être
  chiffrés et accessibles à des opérateurs autorisés.
- Réduire les données personnelles dans logs/export de support; fixer une
  politique de conservation et purge conforme aux obligations du client.

### Limitation des abus

Le backend a des throttles DRF spécifiques à certaines routes, mais ils
dépendent du cache configuré et ne couvrent pas les attaques distribuées. Le
reverse proxy/réseau doit limiter connexions, tailles de corps, débit,
authentification et téléchargements/exports. Les taux adaptés doivent être
mesurés sur le réseau partagé d’une salle pour ne pas bloquer ses employés.

## État `check --deploy`

Le contrôle local de développement émet les avertissements HSTS, HTTPS,
`SECRET_KEY`, cookies Secure et DEBUG décrits dans [security.md](security.md).
Cette configuration n’est pas un profil de production validé. La validation
Windows devra fournir des variables non sensibles de test, sans afficher ou
modifier la vraie clé du client.
