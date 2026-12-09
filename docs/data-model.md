# Modèle de données

Ce diagramme présente les agrégats et relations structurantes, pas toutes les
colonnes ni toutes les tables d’événements. Les modèles Django et migrations
restent l’autorité.

## Clés

`accounts.User`, `Organization` et `Establishment` utilisent UUID. La majorité
des entités métier l’utilisent également. Des tables enfants/historiques
conservent `BigAutoField` (par exemple certaines lignes d’inventaire et de
transfert, et lignes de reçus de paiement). Ne pas convertir les PK existantes.
Les modèles déclarent les FK, contraintes d’unicité, contrôles de plage et
index; voir [architecture PostgreSQL](database-architecture.md).

## ERD métier

```mermaid
erDiagram
  USER ||--o{ ORGANIZATION : owns
  ORGANIZATION ||--o{ ESTABLISHMENT : contains
  USER ||--o{ MEMBERSHIP : assigned
  ESTABLISHMENT ||--o{ MEMBERSHIP : scopes
  GROUP ||--o{ MEMBERSHIP : role
  ORGANIZATION ||--o{ CLIENT : owns
  CLIENT }o--o{ ESTABLISHMENT : linked_through_client_establishment
  CLIENT ||--o{ SUBSCRIPTION : enrolls
  ORGANIZATION ||--o{ SUBSCRIPTION_PLAN : defines
  SUBSCRIPTION_PLAN ||--o{ SUBSCRIPTION_PRICE : priced
  SUBSCRIPTION ||--o{ SUBSCRIPTION_EVENT : history
  ESTABLISHMENT ||--o{ PAYMENT : receives
  CLIENT ||--o{ PAYMENT : pays
  PAYMENT ||--o{ PAYMENT_ALLOCATION : allocates
  SUBSCRIPTION ||--o{ PAYMENT_ALLOCATION : funded_by
  PAYMENT ||--o{ REFUND : refunded
  ESTABLISHMENT ||--o{ CASH_SESSION : operates
  CASH_SESSION ||--o{ CASH_MOVEMENT : records
  CLIENT ||--o{ ATTENDANCE : visits
  ESTABLISHMENT ||--o{ ATTENDANCE : records
  ORGANIZATION ||--o{ COACH_PROFILE : employs
  COACH_PROFILE ||--o{ TRAINING_PROGRAM : authors
  CLIENT ||--o{ TRAINING_ASSIGNMENT : assigned
  COACH_PROFILE ||--o{ TRAINING_ASSIGNMENT : coaches
  CLIENT ||--o{ NUTRITION_ASSIGNMENT : assigned
  ORGANIZATION ||--o{ PRODUCT : catalogs
  PRODUCT ||--o{ STOCK_BALANCE : counted_at
  ESTABLISHMENT ||--o{ STOCK_BALANCE : holds
  PRODUCT ||--o{ PURCHASE_ORDER_LINE : ordered
  PURCHASE_ORDER ||--o{ PURCHASE_ORDER_LINE : contains
  PURCHASE_ORDER ||--o{ PURCHASE_RECEIPT : received
  ESTABLISHMENT ||--o{ STOCK_TRANSFER : source_or_destination
  STOCK_TRANSFER ||--o{ STOCK_TRANSFER_LINE : contains
  ESTABLISHMENT ||--o{ SALE : sells
  SALE ||--o{ SALE_LINE : contains
  SALE ||--o{ SALE_RETURN : returned
  SALE_RETURN ||--o{ SALE_RETURN_LINE : contains
  ORGANIZATION ||--o{ NOTIFICATION_DELIVERY : scopes
  USER ||--o{ NOTIFICATION_DELIVERY : recipient
```

## Isolation et règles

- Chaque installation client possède une base distincte; les données de
  propriétaires différents ne résident pas dans la même base installée.
- Au sein d’une installation, un propriétaire peut posséder plusieurs
  établissements. L’organisation commune ne donne pas automatiquement à un
  utilisateur accès à chaque établissement: l’affectation et les permissions
  servent à délimiter l’accès.
- Certains objets de référence sont organisationnels (catalogue de produits,
  exercices, formules), d’autres ont aussi un établissement (transactions,
  présence, inventaire, caisse).
- Les liens indirects (client-establishment, plan-establishment,
  subscription-establishment) portent des règles métier et contraintes
  d’unicité dédiées.
- Les opérations financières et de stock utilisent des événements, mouvements,
  lignes d’allocation ou journaux d’audit; éviter les suppressions physiques
  non tracées.

Les noms exacts des champs, options `on_delete` et contraintes sont à lire dans
`backend/*/models.py`, `backend/*/models/` et leurs migrations.
