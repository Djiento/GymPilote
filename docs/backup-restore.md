# Sauvegarde et restauration PostgreSQL

## État actuel

Le Compose de développement utilise un volume Docker nommé, mais le dépôt ne
contient pas de sauvegarde automatique ni procédure de restauration
opérationnelle. Un volume PostgreSQL n’est pas une sauvegarde. Les médias
clients résident actuellement dans `backend/media`; ils doivent être protégés
avec la base.

## Politique cible

- Sauvegarde DB quotidienne `pg_dump --format=custom` et sauvegarde avant
  chaque mise à jour.
- Copie des médias, configurations nécessaires et versions de logiciel selon
  la même fenêtre de sauvegarde; établir un manifeste avec date, version et
  empreinte.
- Rétention configurable par le propriétaire (par exemple cycles quotidiens,
  hebdomadaires et mensuels à définir selon capacité et obligations locales).
- Deux copies sur supports contrôlés par le client, dont une déconnectée ou
  physiquement séparée. Le cloud n’est pas obligatoire.
- Chiffrement des sauvegardes stockées hors serveur; clé de déchiffrement
  gardée séparément. Le backup de `.env` inclut des secrets et doit être
  particulièrement protégé.
- Mesurer le RPO (âge maximal des données perdues) et le RTO (délai de remise
  en service) avec chaque client; aucune valeur garantie n’est définie ici.

Un dump PostgreSQL custom est portable et se restaure avec `pg_restore`.
`pg_dump` produit un snapshot cohérent de la base, mais le dossier média
change séparément: pour un point cohérent, mettre l’application en maintenance
ou utiliser un mécanisme de snapshot/manifestes coordonnés. Le test de backup
doit restaurer la base **et** les médias associés.

## Exemple de sauvegarde manuelle

À exécuter dans PowerShell depuis une fenêtre de maintenance ou avec une
procédure d’instantané cohérente. Configurer `PGPASSFILE` avec ACL restrictives
plutôt que passer le mot de passe dans les arguments ou l’historique shell.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupDir = 'E:\GymPilote-Backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
pg_dump --host 127.0.0.1 --port 5432 --username gympilote `
  --format custom --file "$backupDir\gympilote-$stamp.dump" gympilote
robocopy 'C:\ProgramData\GymPilote\media' `
  "$backupDir\media-$stamp" /E /COPY:DAT /R:2 /W:5
```

Adapter les chemins au site. Traiter séparément les codes de sortie
`robocopy` (0–7 signalent généralement copie sans erreur fatale; vérifier la
documentation Windows et les compteurs). Produire ensuite un manifeste avec
la version de l’application, date, taille, résultat de `pg_restore --list` et
hash SHA-256. Ne pas considérer la seule existence du fichier comme une
sauvegarde valide.

## Test de vérification et restauration

1. Réserver une machine/environnement isolé de test avec version PostgreSQL
   compatible; vérifier l’empreinte et la lisibilité de l’archive.
2. Créer une base de test vide et un rôle de test, sans toucher à la base
   source. `pg_restore --list archive.dump` vérifie l’index de l’archive.
3. Restaurer dans la base isolée avec `pg_restore --no-owner --dbname=...`.
   Ne jamais utiliser l’option `--clean` sur une base client active.
4. Restaurer le répertoire média correspondant, appliquer uniquement les
   migrations prévues par la version sauvegardée, puis démarrer l’application
   isolée.
5. Contrôler `manage.py check`, migrations, connexion, nombre d’objets,
   ouverture de dossiers/paiements et lecture de médias. Comparer des
   contrôles métier et logs sans exporter de données personnelles.
6. Documenter durée, taille, erreurs, RPO/RTO observés et date du prochain test.

Répéter ce test avant les premières installations puis à une fréquence
contractuelle. Une restauration en production doit être approuvée par le
propriétaire, précédée d’une copie de l’état actuel et faite avec arrêt
contrôlé des écritures. Préférer restaurer en parallèle puis basculer après
vérification, plutôt que d’écraser une base sans retour arrière.

Référence: [documentation PostgreSQL `pg_dump`](https://www.postgresql.org/docs/17/app-pgdump.html)
et [`pg_restore`](https://www.postgresql.org/docs/17/app-pgrestore.html).
