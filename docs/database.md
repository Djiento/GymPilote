# Base de données — identités et affectations

- `accounts.User` conserve sa clé UUID et sa table historique `users`.
- `Organization.owner` continue de désigner le propriétaire de l'organisation.
- `EstablishmentMembership` rattache un compte à un seul établissement et à
  un groupe de rôle Django. L'organisation est déterminée par l'établissement,
  ce qui évite une paire organisation/établissement incohérente.
- La contrainte unique `(user, establishment)` empêche les affectations en
  double. Le statut `is_active` permet une révocation réversible.
- Les invitations référencent établissement, groupe et invitant. Leur jeton
  brut n'est jamais stocké.
- La migration `establishments.0005` conserve les UUID et recrée la table
  `establishment_memberships` ainsi que la table des invitations; elle n'altère
  pas les clés primaires historiques.

La migration historique `0003` avait supprimé le modèle d'affectation. Dans la
base examinée pour cette phase, `0003` était déjà appliquée et la table
`establishment_memberships` n'existait plus. La migration `0005` réintroduit le
même nom de table; elle ne peut pas restaurer des affectations déjà supprimées
avant cette phase.

## Dossiers clients

- `clients.Client` est identifié par UUID, référence une organisation, et
  possède un code généré aléatoirement avec une contrainte unique par
  organisation. Le compte utilisateur et l'auteur du dossier sont facultatifs;
  la suppression d'un compte utilisateur conserve le dossier client.
- `clients.ClientEstablishment` relie un dossier à plusieurs établissements.
  La combinaison client/établissement est unique; le champ `is_active`
  conserve l'historique des désactivations. La cohérence organisationnelle est
  validée dans le modèle et à l'API.
- `clients.EmergencyContact` conserve plusieurs contacts par dossier et une
  contrainte conditionnelle limite à un seul contact principal.
- Les dossiers archivés ne sont pas supprimés. Les photos sont stockées sous
  `MEDIA_ROOT/clients/<uuid-organisation>/` avec un nom UUID.

La migration additive `clients.0001_initial` crée les dossiers, les
associations et les contacts d'urgence. Elle ne modifie aucune table historique.

## Paiements et caisse

L'application `finance` utilise des UUID pour les opérations métier et conserve
les références organisation/établissement. `PaymentAllocation` rattache les
versements aux souscriptions sans réécrire leur montant dû. Les reçus,
remboursements, clôtures, mouvements de caisse et événements d'audit sont des
enregistrements historiques protégés contre la suppression.

Les montants utilisent des décimaux et restent dans la devise opérationnelle
de l'établissement. Les caisses imposent la même devise que l'établissement;
les rapports regroupent séparément les devises. `finance.0001_initial` crée
les tables et insère les six moyens de paiement standards ainsi que des
catégories initiales pour les organisations existantes. Les nouvelles
organisations reçoivent ces catégories par signal.

## Présences

L'application `attendance` ajoute quatre tables via une migration initiale
additive : `Attendance`, `AccessAttempt`, `AttendanceEvent` et `AccessPolicy`.
Elles référencent les UUID existants des organisations, établissements,
clients, abonnements et utilisateurs; aucune clé primaire historique n'est
modifiée.

La contrainte partielle `one_open_attendance_per_client` empêche deux visites
ouvertes d'un même membre dans un établissement. Des contraintes valident
l'ordre entrée/sortie et l'état `COMPLETED`. Les tentatives et événements
conservent leurs traces, et les présences annulées restent dans l'historique.
Les détails opérationnels sont dans [attendance.md](./attendance.md).

## Entraînement et nutrition

L'application `training` conserve des clés UUID et ajoute ses tables par une
migration initiale additive. `CoachProfile` réutilise `accounts.User`; les
affectations `CoachEstablishment` et `CoachMemberLink` délimitent les salles et
membres suivis. Les programmes sportifs séparent les modèles des copies figées
attribuées, et `TrainingAssignmentEvent`/`TrainingAuditEvent` tracent les
transitions.

Les séances, inscriptions, entraînements réalisés et séries utilisent des
relations protégées et des contraintes d'intégrité. L'inscription verrouille
la séance et le membre pour vérifier capacité et conflits de réservation. Les
mesures et objectifs sont historisés sous forme de décimaux.

Les tables `NutritionProgram`, `NutritionWeek`, `NutritionDay`,
`NutritionMeal`, `MealFood` et `MealFoodAlternative` représentent les modèles
et leurs copies attribuées; un changement du modèle ne modifie pas le snapshot.
`FoodDiaryEntry`/`FoodDiaryItem` stockent les repas réellement renseignés,
séparément de la structure planifiée. Les macros facultatives sont des
décimaux attachés à une quantité de référence, jamais calculés ou inventés par
l'application.
`fiber_g` est une valeur alimentaire facultative non négative. Les exercices
des snapshots sportifs conservent leurs données descriptives même si le
catalogue ou le modèle source est modifié ou archivé.

Les migrations `training.0001_initial`, `training.0002` et `training.0003`
créent le domaine, complètent les snapshots, les rattachements coach-membre,
les corrections d'entraînement et les fibres alimentaires; aucune clé historique
d'organisation, d'établissement, de client ou de compte n'est convertie.
L'architecture et les relations sont détaillées dans [training.md](./training.md).

## Stocks, ventes et notifications

Les applications `inventory`, `sales` et `notifications` utilisent des UUID
pour leurs identifiants métier. Les stocks sont maintenus dans
`StockBalance(establishment, product)` avec contrainte d'unicité. Les entrées
et sorties sont historisées dans `StockMovement`.

Les achats utilisent `PurchaseOrder`/`PurchaseReceipt` avec clés
d'idempotence. Les transferts déplacent le stock uniquement lors de la
réception destination. Les inventaires produisent des mouvements de correction.

Les ventes utilisent `Sale`/`SaleLine` et réutilisent `finance.Payment` et
`finance.Refund`. Les notifications internes sont isolées par `recipient`;
les livraisons externes sont historisées avec tentatives et antidoublon.

Les moyens de paiement intégrés sont créés par la migration initiale Finance.
Le signal `post_migrate` les vérifie également afin qu'un `flush` de la base de
test ne laisse pas les tests suivants sans leurs données de référence. Cette
synchronisation est additive (`get_or_create`) et ne remplace ni ne supprime
les configurations existantes.
