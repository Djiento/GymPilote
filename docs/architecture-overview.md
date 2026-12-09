# Architecture générale

## Modèle d’installation

Chaque propriétaire reçoit une installation indépendante : serveur central,
base PostgreSQL, fichiers médias, configuration et sauvegardes sous son
contrôle. GymPilote n’est pas un SaaS partagé. Plusieurs établissements d’un
même propriétaire utilisent une base centrale unique; il n’y a pas de
réplication métier ou de synchronisation de bases.

Le dépôt contient aujourd’hui le backend Django et les services de
développement. Le frontend Next.js et les services de production restent à
construire et tester.

```mermaid
flowchart LR
  Browser[Postes de salle / navigateur]
  Proxy[Reverse proxy HTTPS cible]
  Next[Frontend Next.js futur]
  Django[Django REST API]
  DB[(PostgreSQL installation client)]
  Files[(Médias / reçus locaux)]
  Worker[Worker notifications]
  Remote[Établissement distant]
  WG[WireGuard cible]
  Backup[(Sauvegardes contrôlées par le client)]
  Browser -->|LAN HTTPS| Proxy
  Remote -->|Tunnel chiffré| WG --> Proxy
  Proxy --> Next
  Proxy -->|/api et /admin| Django
  Django --> DB
  Django --> Files
  Worker --> DB
  Django -->|Internet facultatif: SMS / WhatsApp| Ext[API fournisseurs]
  DB --> Backup
  Files --> Backup
```

## Frontières de fonctionnement

Les clients, abonnements, encaissements en espèces, caisse, présences, gestion
locale des coachs, stocks, ventes et rapports existants résident dans Django et
PostgreSQL et peuvent fonctionner sur le LAN sans Internet. Cela n’implique
pas une disponibilité hors ligne sur un poste isolé.

SMS, WhatsApp Cloud API, paiements opérateurs, e-mail SMTP, téléchargement de
paquets et accès des sites distants nécessitent une connectivité externe. Si
Internet tombe, les opérations locales continuent; les sites distants
deviennent inaccessibles sans tunnel vers le serveur central. Les livraisons
externes restent dans la base et le worker peut les reprendre lorsque le
réseau revient.

## Documents liés

Voir [backend](backend-architecture.md), [données](database-architecture.md),
[réseau](network-architecture.md) et [déploiement Windows](windows-deployment.md).
