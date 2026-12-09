# Runbook — exercice de sauvegarde/restauration

À effectuer uniquement sur une copie de test. La procédure complète et les
commandes figurent dans [backup-restore.md](../backup-restore.md).

## Avant l’exercice

- Confirmer l’autorisation et la fenêtre de maintenance.
- Sélectionner une sauvegarde précise et son lot de médias correspondant.
- Vérifier hash, lisibilité de l’archive et stockage séparé.
- Créer une VM/base de test isolée; noter version PostgreSQL et application.

## Exécution

1. Restaurer dans une nouvelle base de test, jamais sur la production/source.
2. Restaurer les médias dans le répertoire de cette instance.
3. Démarrer l’application isolée et vérifier santé, login, un dossier client,
   une souscription, un paiement et des fichiers média représentatifs.
4. Vérifier que les fonctions externes sont en mode mock/désactivées afin de
   ne pas envoyer SMS/WhatsApp ou provoquer un paiement réel.
5. Mesurer le délai, relever les erreurs, contrôler l’espace et détruire la
   VM selon la procédure approuvée une fois l’exercice archivé.

## Résultat attendu

Une archive lisible et une restauration cohérente DB+médias. Archiver date,
version, résultat, durée et actions correctives. Un fichier créé sans exercice
de restauration ne satisfait pas le contrôle.
