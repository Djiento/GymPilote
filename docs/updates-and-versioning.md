# Mises à jour et versionnement

## Version de livraison

Chaque paquet doit identifier une version applicative immuable, la version de
Python, Django, DRF, PostgreSQL prise en charge, les dépendances verrouillées,
la date et les migrations incluses. Le dépôt n’a pas actuellement de
processus de build/release ou de mise à jour Windows livré; cette section est
la procédure cible.

## Mise à jour en ligne ou hors ligne

Le même paquet vérifié doit pouvoir être remis par téléchargement ou support
physique. Vérifier signature numérique et hash transmis séparément; ne pas
exécuter un paquet reçu par messagerie sans authentification de la source.

1. Lire les notes de version, prérequis et ordre des migrations.
2. Contrôler espace disque, état PostgreSQL, version installée, connectivité
   disque, services et santé applicative.
3. Créer et vérifier un backup apparié de la DB, médias et configuration.
4. Prévoir une fenêtre d’intervention et prévenir les utilisateurs; suspendre
   les écritures et arrêter proprement Django, workers et frontend.
5. Garder les binaires précédents dans un répertoire versionné; remplacer le
   code sans toucher aux données sous `ProgramData`.
6. Installer les dépendances verrouillées, appliquer `manage.py migrate` avec
   le compte de service et collecter les statiques de cette version.
7. Redémarrer dans l’ordre, contrôler santé, login, transactions non
   financières de test et journaux.
8. Consigner version, résultat, sauvegarde, migrations et opérateur.

## Retour arrière

Revenir au binaire précédent n’annule pas les migrations. Une migration
destructive ou non rétrocompatible interdit le retour simple au code antérieur.
Privilégier les changements DB « expand/contract » et compatibilité de deux
versions lorsque possible. Si restauration nécessaire, arrêter les écritures,
restaurer DB **et médias appariés** en environnement parallèle ou procédure
validée, puis vérifier avant bascule. Ne jamais improviser `migrate zero`,
`--fake` ou une restauration par-dessus les données courantes.

## Mises à jour sans Internet

Fournir un paquet signé avec manifeste de versions, dépendances, migrations,
hash, instructions, espace requis et procédure de secours. Transporter le média
et les dumps uniquement sur support contrôlé et chiffré. Appliquer exactement
la même sauvegarde, fenêtre, migration, smoke-test et consignation que pour une
mise à jour en ligne. Le système de mise à jour automatique n’existe pas
encore.
