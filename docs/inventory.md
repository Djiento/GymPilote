# Phase 8 — Stocks et approvisionnements

## Modèle

- Les produits appartiennent à une organisation et sont identifiés par SKU unique.
- Les stocks sont maintenus dans `StockBalance` par établissement et produit.
- Les mouvements restent immuables et constituent la trace des entrées/sorties.
- La valorisation initiale utilise le coût moyen pondéré (CUMP).
- Les montants sont conservés dans la devise du produit/établissement.

## Approvisionnements

Une commande suit : `DRAFT → VALIDATED → PARTIALLY_RECEIVED/RECEIVED`.
Une réception utilise une clé d'idempotence; rejouer la même réception ne crée ni mouvement ni stock supplémentaire.

## Transferts

`DRAFT → IN_TRANSIT → RECEIVED`. La sortie source est réalisée à la validation. L'entrée destination uniquement à la réception.

## Inventaires

Après comptage, la validation compare quantité théorique et quantité comptée puis crée des mouvements `INVENTORY`. Une session validée ne peut pas être réappliquée.
