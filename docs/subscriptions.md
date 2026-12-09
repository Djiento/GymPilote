# Gestion des abonnements

## Formules et tarifs

Les formules appartiennent à une organisation. Leur code est unique dans cette
organisation. Une formule peut être publiée dans plusieurs établissements et
chaque établissement possède ses propres périodes tarifaires, dans sa devise
opérationnelle.

Les tarifs sont des périodes inclusives : `valid_from` et `valid_until` sont
tous deux applicables. Une nouvelle période ne peut pas chevaucher une période
active existante. Les tarifs enregistrés ne sont pas modifiables depuis
l'administration; un nouveau tarif doit être créé pour changer le prix.

Les souscriptions conservent le nom et le code de la formule, sa durée, le
montant initial, la remise, la devise et les limites de pause tels qu'ils
étaient au moment de la vente. Leur historique ne dépend donc pas des
modifications ultérieures de la formule ou du tarif.

## Calcul des dates

Les dates de début et de fin sont des dates locales à l'établissement. La date
de fin est **incluse** dans la période de validité.

- Les durées en jours ajoutent le nombre de jours indiqué.
- Les semaines correspondent à sept jours par semaine.
- Les mois et années avancent sur le calendrier, puis la date de fin est la
  veille de la borne exclusive obtenue.
- Si le jour n'existe pas dans le mois cible, il est ramené au dernier jour de
  ce mois. Par exemple, un mois commencé le 31 janvier finit le 27 février
  (ou le 28 en année bissextile).
- Une souscription d'un an commencée le 29 février finit le 27 février de
  l'année suivante avec cette règle de borne exclusive puis de fin incluse.

## Statuts et transitions

Une souscription est créée en `PENDING_PAYMENT`. Cette phase ne crée aucun
paiement et ne prétend pas qu'un paiement a été reçu.

- `PENDING_PAYMENT` : activable par une confirmation de paiement future ou par
  une activation manuelle explicitement autorisée et motivée.
- L'activation devient `SCHEDULED` si la date de début est future, sinon
  `ACTIVE`.
- La commande de synchronisation bascule `SCHEDULED` vers `ACTIVE` à la date de
  début et marque `ACTIVE`, `SCHEDULED` ou `SUSPENDED` comme `EXPIRED` le
  lendemain de la date de fin incluse.
- `ACTIVE` peut passer à `PAUSED`, `SUSPENDED` ou `CANCELLED`.
- `PAUSED` peut reprendre vers `ACTIVE` ou `EXPIRED`; la reprise ajoute les
  jours complets de pause à la date de fin.
- `SUSPENDED` peut être réactivé vers `ACTIVE`, `SCHEDULED` ou `EXPIRED`.
- `CANCELLED` et `EXPIRED` sont terminaux. Un renouvellement ou un changement
  de formule crée une nouvelle souscription et conserve l'ancienne.

Toute transition métier crée un événement immuable avec l'acteur, la date,
les valeurs pertinentes et le motif. Une souscription ne peut être supprimée.

## API

Les routes sont sous `/api/` :

- `/subscription-plans/` : CRUD des formules (suppression désactivée).
- `/subscription-plans/{id}/prices/` : consulter et créer des périodes de prix.
- `/subscription-plans/{id}/prices/{price_id}/deactivate/` : retirer un tarif
  des nouvelles ventes sans supprimer son historique.
- `/subscription-plans/{id}/availability/` : consulter et publier/retirer une
  formule par établissement.
- `/subscriptions/` : création et liste paginée avec filtres et recherche.
- `/subscriptions/{id}/activate/`, `renew/`, `pause/`, `resume/`, `suspend/`,
  `reactivate/`, `cancel/`, `change-plan/`.
- `/subscriptions/{id}/history/` et `/establishments/`.
- `/subscriptions/expiring/?days=7`, `/expired/` et `/statistics/`.
- `/clients/{client_id}/subscriptions/` : abonnement actuel, prochain abonnement
  programmé et historique paginé du client.

Les champs d'une souscription vendue sont en lecture seule. Les changements
passent par les actions dédiées et leurs services métier.

## Synchronisation périodique

Exécuter régulièrement depuis le dossier `backend/` :

```bash
python manage.py sync_subscription_statuses
```

La commande utilise le fuseau horaire de chaque établissement et peut être
planifiée par le système d'exploitation. Chaque souscription est traitée dans
sa propre transaction. Aucune dépendance à un service externe n'est requise.

## Frontière avec les paiements

L'activation manuelle nécessite un motif et une permission spécifique.
`activate_after_finance_payment` est appelé par le service financier après une
confirmation explicite. L'activation exige des allocations confirmées couvrant
le montant dû, sauf si l'établissement a activé l'acompte et configuré son
seuil. Le service d'abonnements ne crée ni paiement, remboursement, prorata ni
reçu.
