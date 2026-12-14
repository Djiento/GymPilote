# Phase 11.5 — Tableaux de bord, statistiques et reporting

## Réalisation

- Le tableau de bord `/dashboard` présente les indicateurs financiers, clients, abonnements, fréquentation, séances, ventes et stocks selon les permissions renvoyées par le compte.
- Les rapports `/reports`, `/reports/sales`, `/reports/inventory` et `/reports/operations` proposent des filtres communs : aujourd’hui, semaine, mois, trimestre, année et période personnalisée. Les bornes validées sont envoyées aux endpoints statistiques.
- Les graphiques Recharts réutilisent les séries d’abonnements, fréquentation et activité coach renvoyées par Django. Les moyens de paiement sont ventilés par statut et devise; aucun graphique ne cumule différentes devises.
- Export CSV disponible sur les agrégats déjà chargés et autorisés; les valeurs sont échappées et préfixées pour neutraliser les formules de tableur. L’impression navigateur propose une mise en page imprimable. Aucun nouveau paquet n’est ajouté.

## Sources backend réutilisées

- Finances : `/api/financial-reports/dashboard/`, `/payments/`, `/expenses/`, `/cash/`. Période `start/end`, établissement actif. Les totaux par devise, remboursements confirmés, dépenses payées, paiements en attente et net opérationnel proviennent du calcul backend.
- Abonnements : `/api/subscriptions/statistics/` avec `establishment_id`, `from` et `to`; fournit statuts, renouvellements, formules, dates de souscription et expirations proches.
- Clients : `/api/clients/` avec filtre d’établissement, statut et bornes `created_after/created_before`; le nombre total paginé du queryset scoped est utilisé, jamais le nombre de lignes chargées.
- Fréquentation : `/api/attendance/dashboard/`, `/reports/` et `/peak-hours/`; bornes `start_date/end_date`; séries et comparaison précédente calculées avec les fuseaux horaires backend.
- Entraînements : `/api/training/reports/` avec établissement et dates; séances, participations, coachs et activité par coach.
- Ventes : `/api/sales/reports/` avec `establishment_id` et `start_date/end_date`; valeurs limitées au contrat existant.
- Stocks : `/api/inventory/stocks/valuation/`, `/alerts/` et `/movements/`; la valeur suit la valorisation CUMP fournie par Django. L’historique reste identifié comme paginé.

## Définitions affichées

- « Paiements confirmés bruts » somme les paiements confirmés, partiellement remboursés ou remboursés avant déduction des remboursements.
- « Remboursements confirmés » et « paiements en attente » sont séparés. « Net opérationnel » reprend l’agrégat Django (paiements bruts moins remboursements confirmés et dépenses payées); il ne s’agit pas d’un solde de caisse.
- Les montants sont présentés par code devise ISO. Les comparaisons financières portent sur des périodes de même durée et associent les montants par devise; elles n’appliquent aucun taux de change.
- Un client actif est un dossier au statut client ACTIVE. Un abonnement actif est une souscription au statut ACTIVE; ces populations sont distinctes.
- Les présences distinguent visites et membres uniques. La comparaison de fréquentation utilise `previous_period` calculé par l’API.
- Le taux d’entraînement est le taux de participation retourné par Django, non calculé dans l’interface.

## Permissions

Les sources sont interrogées seulement si le compte possède le droit correspondant : `view_financial_reports`, `view_subscription_statistics`, `view_client`, `view_attendance_reports`, `view_training_reports`, `view_sales`, `view_inventory`. L’export financier est inclus dans le CSV uniquement avec `export_financial_reports`; la fréquentation nécessite `export_attendance_reports`. Les autres lignes d’export sont bornées aux sources accessibles à l’utilisateur. Les endpoints Django continuent d’appliquer leur propre scope et throttling.

## Limites des endpoints existants

- L’API financière ne fournit pas de série temporelle par jour/semaine/mois. Le tableau de bord compare les agrégats de deux périodes de durée égale et le rapport expose la ventilation par devise/moyen/statut sans inventer de courbe.
- Le rapport de ventes ne fournit pas de séries temporelles ni une ventilation des moyens de paiement. Son `returns_count` est global et n’est pas borné par les dates; l’interface le libelle comme compte API total.
- Les mouvements de stock affichés correspondent à la page paginée renvoyée, pas à un total global; les endpoints de valorisation et alertes ne prennent pas de période.
- Les indicateurs de coach dépendent des champs du rapport backend. Aucun nombre manquant n’est déduit de listes partielles.
- Excel n’est pas ajouté : aucun mécanisme existant ne le justifie, et le CSV agrégé répond au besoin sans dépendance supplémentaire.

## Tests et contrôles

Tests frontend des bornes calendaires, période précédente, neutralisation CSV et contrat de query API dans `frontend/src/lib/reporting-api.test.ts`.

- `npm run lint` : réussi.
- `npx tsc --noEmit` : réussi.
- `npm test` : 36 tests réussis, 0 échec (6 fichiers).
- `npm run build` : réussi.
- `backend/.venv/bin/python manage.py check` : réussi, aucun problème.
- `backend/.venv/bin/python manage.py makemigrations --check --dry-run` : réussi, aucune migration manquante. L'accès PostgreSQL du sandbox a d'abord déclenché un avertissement de vérification d'historique; relancé dans l'environnement autorisé, le contrôle a terminé sans avertissement et sans changement.
- `backend/.venv/bin/python manage.py test --keepdb` : 260 tests réussis, 0 échec; base de test conservée.

## Préservation

Aucun modèle, endpoint backend, migration ou dépendance n’est modifié dans cette livraison. Les données PostgreSQL et le volume sont conservés. Les Phases 1 à 11.4 restent en place; la Phase 11.6 n’est pas commencée.
