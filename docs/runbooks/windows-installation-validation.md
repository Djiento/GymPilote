# Runbook — valider un paquet Windows (futur)

Cette procédure s’applique au futur installateur seulement. Ne pas annoncer une
installation prise en charge avant de l’avoir exécutée sur VM propre.

1. Repartir d’une VM de test Windows prise en charge et relever les mises à
   jour, locale, disque, réseau, antivirus et droits initiaux.
2. Vérifier signature du paquet et hash depuis un canal distinct.
3. Lancer installation standard et silencieuse; contrôler les services,
   comptes, ACL `ProgramData`, ports ouverts et absence de secrets en clair
   dans logs/arguments.
4. Vérifier que l’administrateur initial est configuré par canal sûr, puis
   que la session, CSRF, HTTP→HTTPS et sélection d’établissement fonctionnent.
5. Tester une transaction dans un dataset fictif, l’arrêt/redémarrage Windows,
   la perte Internet et l’indisponibilité d’un worker.
6. Créer un backup DB+médias, le restaurer sur une autre VM et comparer les
   parcours métier.
7. Installer une mise à jour avec migration, vérifier la santé, puis tester
   le retour arrière documenté sur clone séparé.
8. Tester réparation et désinstallation: code retiré, données préservées par
   défaut, services arrêtés, aucune base ni média supprimé.
9. Archiver le rapport, versions, hashes et résultats sans données sensibles.

Résultat négatif sur un test de sécurité, migration, restauration ou
préservation bloque la release.
