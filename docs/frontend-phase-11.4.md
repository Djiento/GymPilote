# Phase 11.4 — Frontend stocks, ventes, notifications et rapports

## Routes

- `/inventory`, `/inventory/products`, `/inventory/categories`
- `/suppliers`, `/inventory/orders`, `/inventory/movements`, `/inventory/transfers`, `/inventory/counts`
- `/sales/pos`, `/sales/history`, `/sales/returns`
- `/notifications`
- `/reports`, `/reports/sales`, `/reports/inventory`, `/reports/operations`

Les pages partagent le client API de session/CSRF existant, les composants de tableau, les états, les badges, les notifications visuelles et le sélecteur d’établissement de la Phase 11.1.

## Audit et parcours exposés

Les vues et serializers des apps `inventory`, `sales` et `notifications` ont été examinés. Le frontend utilise `/api/inventory/{categories,products,suppliers,purchase-orders,stocks,movements,transfers,inventories}/`, `/api/sales/{sales,returns,reports}/` et `/api/notifications/{notifications,deliveries}/`. Les actions utilisées incluent `validate_order`, `receive`, `validate_transfer`, `validate_inventory`, `finalize`, `approve`, `read` et `retry`. Django applique la portée établissement/organisation, les validations et les transitions d’état.

Produits et catégories sont listables, créables et modifiables; fournisseurs sont listables et créables. Les commandes d’achat sont créées sur une ligne, validées et réceptionnées pour le reliquat. Les transferts sont créés sur une ligne, validés et reçus. Les inventaires sont lancés avec les quantités saisies puis validés. Le POS prend prix et devise opérationnelle depuis l’API, consulte le solde courant et laisse Django finaliser le paiement. Historique des ventes, données de détail, demandes de retour, notifications, livraisons et rapport commercial sont raccordés aux endpoints existants.

## Permissions

Les contrôles d’affichage utilisent les codenames constatés : `view_inventory`, `manage_inventory`, `manage_suppliers`, `manage_purchase_orders`, `manage_stock_transfers`, `manage_inventory_counts`, `view_sales`, `manage_sales`, `process_returns`, `view_notifications` et `manage_notifications`. Les permissions backend restent l’autorité finale.

## Limites relevées

- Les ViewSets ne déclarent pas de filtres de recherche/établissement pour ces ressources. Les écrans bornent localement les données disponibles au contexte actif; la recherche de produits s’applique à la page chargée. La navigation DRF à 25 lignes est raccordée aux listes principales, sans filtre serveur permettant d’obtenir un résultat exhaustif de recherche.
- `sales/reports/` fournit ventes finalisées, revenu, dix produits les plus vendus et un nombre global de retours. Il ne fournit ni séries temporelles, ni ventilation de paiements, ni remboursements par période. Les indicateurs affichés respectent cette portée.
- L’API n’expose pas d’action de modification des lignes d’inventaire après création; les quantités sont donc saisies au démarrage.
- `retry` traite immédiatement la livraison côté backend après remise en pending. L’écran utilise le statut retourné et ne simule aucun succès.
- Les commandes et transferts n’acceptent qu’une ligne par soumission dans l’interface. La sélection de client n’est pas proposée au POS.
- Les moyens de paiement du POS viennent de la configuration active de l’établissement. Une session ouverte est requise pour les espèces; les autres paiements restent au statut retourné par Django.
- Notifications de compte et livraisons externes sont séparées. Les secrets fournisseurs ne sont pas affichés.

## Tests et lancement

Tests ciblés de contrat API dans `src/lib/operations-api.test.ts`. Résultats finaux : lint réussi; TypeScript réussi; 32 tests frontend réussis (5 fichiers); build de production réussi. Côté backend, `manage.py check` ne signale aucun problème et `makemigrations --check --dry-run` répond `No changes detected`, avec un avertissement de connexion à PostgreSQL. `manage.py test --keepdb` n’a pas pu démarrer : PostgreSQL n’est pas joignable depuis cet environnement. Aucun état de base n’a été supprimé ou réinitialisé. Démarrer Django, puis `npm run dev` dans `frontend/`.

## Préservation du projet

Aucun fichier backend, modèle, migration ni donnée n’a été modifié. Aucune base ni volume n’a été réinitialisé; aucune migration n’a été supprimée ou falsifiée. Les phases précédentes restent en place et la Phase 11.5 n’est pas commencée.
