# Documentation GymPilote

Ce dossier décrit l’état constaté du backend et le déploiement cible. Il ne
signifie pas que l’installateur Windows, le frontend ou l’exploitation
WireGuard sont déjà livrés. Les références de code correspondent au dépôt
audité le 7 décembre 2026.

## Parcours

1. [Vue d’ensemble](architecture-overview.md) et [architecture backend](backend-architecture.md)
2. [Architecture PostgreSQL](database-architecture.md) et [modèle de données](data-model.md)
3. [Référence API](api-reference.md), [inventaire API](api-audit.md) et [OpenAPI](openapi.md)
4. [Déploiement Windows cible](windows-deployment.md), [réseau](network-architecture.md) et [WireGuard](wireguard-deployment.md)
5. [Sauvegarde/restauration](backup-restore.md), [mises à jour](updates-and-versioning.md), [journaux/maintenance](logging-and-maintenance.md)
6. [Sécurité du déploiement](security-deployment.md), [dimensionnement](hardware-requirements.md) et [feuille de route d’installation](installation-roadmap.md)
7. [Runbooks](runbooks/)

Les écrans frontend livrés pour la Phase 11.3 et leurs limites sont décrits dans
[frontend-phase-11.3.md](frontend-phase-11.3.md).

Les décisions de séparation entre GymPilote Client et le futur produit
commercial [GymPilote Business](gympilote-business-architecture-decisions.md)
sont prévisionnelles; Business n’est pas développé ni connecté à Client.

## État technique vérifié

- Backend Django 5.2, Python 3.12, DRF 3.18.3, PostgreSQL et sessions Django.
- Douze applications Django installées (`core` et onze domaines métier) dans
  `backend/config/settings.py`.
- Identifiants mixtes : UUID pour la majorité des entités, BigAutoField pour
  certaines tables historiques ou enfants. Aucune conversion globale n’est
  prévue.
- `compose.yaml` ne lance que PostgreSQL et sert au développement; il ne
  décrit pas une pile de production.
- Le frontend Next.js est livré sous `frontend/`. La configuration de service
  Windows, le reverse proxy de production, la sauvegarde/restauration
  automatisée et l’installateur `.exe` ne sont pas encore livrés.
- La procédure de création et de connexion du premier propriétaire est
  documentée dans [authentification](authentication.md).
- Les commandes `process_notifications` et `sync_subscription_statuses`
  existent. Le worker de notifications sait tourner en boucle; son lancement
  permanent n’est pas configuré dans le dépôt. La synchronisation des
  abonnements ne dispose pas non plus d’un ordonnanceur configuré.
- PostgreSQL est configuré pour écouter sur `127.0.0.1:5432` dans Compose;
  ne pas recopier ce port dans un pare-feu Internet.

## Limites et validation

Les recommandations Windows doivent être validées sur les versions de Windows
et de PostgreSQL retenues avant publication. Les diagrammes sont des cibles
documentées, pas une preuve de déploiement. Les procédures de restauration
doivent être répétées sur un environnement de test avant la première mise à
jour client.
