# Déploiement Windows — architecture cible

> Ce document est une proposition d’architecture et une liste de travaux. Le
> dépôt ne contient actuellement ni services Windows, ni Caddy, ni Waitress,
> ni frontend, ni installateur. Aucun scénario Windows n’a encore été validé.

## Composants recommandés

| Composant | Proposition cible | État du dépôt |
|---|---|---|
| PostgreSQL | Service Windows PostgreSQL 17, données sur volume dédié | Compose de développement uniquement |
| Backend | Django via Waitress WSGI sur loopback; service géré par WinSW | WSGI Django présent; Waitress absent des dépendances |
| Frontend | Next.js futur, sortie autonome `standalone`, Node runtime embarqué | Aucun frontend présent |
| Reverse proxy | Caddy, un seul point HTTPS pour `/`, `/api/`, `/admin/`; service WinSW ou service Windows | Absent |
| Worker notifications | `manage.py process_notifications --loop`; service dédié WinSW | Commande présente, supervision absente |
| Échéances abonnement | Task Scheduler lançant `sync_subscription_statuses` périodiquement | Commande présente, planification absente |
| VPN | WireGuard sur serveur et profils clients par site distant | Architecture décidée, aucune configuration livrée |

Waitress est un serveur WSGI Python qui supporte Windows; il convient mieux à
cette cible qu’un serveur de développement Django. WinSW enveloppe un processus
en service Windows. Caddy est recommandé comme proxy simple avec support des
services Windows et reverse proxy; HTTPS local avec son CA interne nécessite
de distribuer et approuver le certificat racine sur les appareils. Sources
officielles dans la section Références.

Le choix WSGI convient au backend actuel, qui n’expose pas de besoins ASGI
spécifiques. Réévaluer avec des tests de charge et vérifier le support de
chaque dépendance sur Windows. La présence d’`asgi.py` seule ne justifie pas
ASGI.

## Isolation des chemins et comptes

- Binaires et code versionné: `C:\Program Files\GymPilote\` en lecture seule
  pour les comptes ordinaires.
- Données, `.env`, médias, logs et backups: `C:\ProgramData\GymPilote\` avec
  ACL limitées au compte de service, administrateurs système et opérateurs
  autorisés.
- Données PostgreSQL: répertoire choisi par l’installateur PostgreSQL, distinct
  du code; pas dans le dossier d’installation applicatif.
- Chaque service a un compte Windows non interactif dédié avec droits minimaux.
  Le compte Django accède à PostgreSQL via loopback et aux médias nécessaires.

Les mots de passe ne sont pas passés sur la ligne de commande, inscrits dans
les scripts d’installation ou affichés dans les logs. La génération du
`SECRET_KEY` et du secret DB doit avoir lieu à l’installation; les fichiers
secrets doivent être protégés par ACL. Les sauvegardes qui les contiennent
doivent être chiffrées hors machine.

## Services, démarrage et vérification

Ordre cible: PostgreSQL sain → Django → worker/planificateur → Next.js → Caddy.
Chaque service doit redémarrer avec délai progressif, écrire logs séparés et
avoir un contrôle de disponibilité HTTP interne. Caddy publie seulement 443
(et redirige 80 si souhaité); Django, Next et PostgreSQL restent liés à
localhost. Les pares-feux autorisent le proxy depuis LAN et VPN et UDP
WireGuard côté WAN, jamais PostgreSQL.

La future procédure d’installation doit installer les prérequis en mode
silencieux, préparer les répertoires et ACL, générer les secrets, configurer
PostgreSQL, appliquer les migrations, créer l’administrateur initial par un
flux d’initialisation à secret à usage unique, enregistrer les services,
tester la santé puis afficher le résultat. Ce mécanisme de création initiale
sécurisée n’est pas encore implémenté: ne pas mettre le mot de passe dans
l’installateur.

## Choix de packaging

Proposition: Inno Setup pour construire plus tard un installateur signé,
avec composants prérequis installés automatiquement depuis des paquets
officiels vérifiés par signature/hash. Installer CPython 3.12 automatiquement
ou embarquer une distribution testée; ne demander aucune installation
manuelle au client. Livrer les wheels Python contrôlées et versions épinglées.
Le runtime Node compatible et le serveur Next standalone seront embarqués dans
la livraison frontend lorsqu’il existera. PostgreSQL Windows via l’installateur
EDB officiel, en validant son mode silencieux, le service et la licence de
redistribution. Ne pas bundler arbitrairement le binaire WireGuard sans
confirmer ses conditions de distribution et son processus d’élévation.

La désinstallation retire les services et les binaires mais conserve
`ProgramData`, données PostgreSQL, médias, configuration et backups par défaut.
Une suppression de données doit être une étape distincte, explicite et
confirmée par l’opérateur, avec backup récent vérifié.

## Modes comparés

- **Services Windows natifs**: à privilégier pour PostgreSQL; adaptés aux
  services Windows installés. Pas directement adaptés aux processus Python ou
  Node sans exécutable/service wrapper.
- **WinSW**: recommandé pour envelopper Waitress, Next et le worker avec
  installation, arrêt et redémarrage supervisés. NSSM reste une alternative,
  mais éviter de gérer deux wrappers différents dans la première livraison.
- **Caddy**: recommandé comme proxy en raison d’une configuration lisible et
  du support explicite Windows; conserver son état/certificats CA dans un
  répertoire persistant et protégé.
- **Docker**: reste outil de développement, non requis chez le client.
- **Fichier `.bat`**: pratique pour diagnostic manuel seulement, pas pour la
  supervision ou le démarrage de production.

## Sources techniques

- [Checklist de déploiement Django](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- [Waitress](https://docs.pylonsproject.org/projects/waitress/en/stable/)
- [WinSW](https://winsw.github.io/)
- [Caddy comme service Windows](https://caddyserver.com/docs/running)
- [Reverse proxy Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
- [HTTPS interne Caddy](https://caddyserver.com/docs/automatic-https)
- [Sortie standalone Next.js](https://nextjs.org/docs/app/api-reference/config/next-config-js/output)
- [Installateur PostgreSQL Windows](https://www.postgresql.org/download/windows/)
- [Inno Setup](https://jrsoftware.org/isinfo.php)
