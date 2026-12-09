# Consolidation phase 8 — état technique

## Transactions et concurrence

Les réceptions verrouillent maintenant la commande avant de vérifier son état
et de consommer les quantités restantes. Cela sérialise les clés différentes
comme les relectures de la même clé; la contrainte unique existante protège
également la clé d'idempotence. Les validations de commande, transfert,
inventaire, vente et retour relisent leur état après acquisition du verrou.
Les lignes de produits sont verrouillées dans l'ordre du produit afin de réduire
les interblocages entre opérations multi-produits.

Les ventes, réceptions, transferts, inventaires, ajustements et retours restent
dans des transactions atomiques; les contraintes de stock non négatif,
d'unicité et de clé d'idempotence existantes restent en place. Un retour
additionne les quantités demandées par ligne avant toute mutation, évitant le
contournement du plafond avec deux lignes identiques. Une vente partiellement
retournée conserve son état `FINALIZED`.

Ces protections reposent sur les verrous de lignes PostgreSQL. Les tests
`TestCase` séquentiels ne démontrent pas à eux seuls le comportement sous
concurrence; exécuter les tests avec PostgreSQL est indispensable.

## Matrice des rôles phase 8

| Rôle | Catalogue / fournisseurs | Achats / stock | Transferts / inventaires | Ventes / retours | Notifications externes |
|---|---|---|---|---|---|
| Owner, Admin | Gestion complète | Gestion complète | Gestion complète | Consultation et gestion | Gestion |
| Manager | Gestion catalogue, fournisseurs | Gestion achats et stock | Gestion | Consultation, ventes, retours | Gestion |
| Receptionist | Aucun droit phase 8 par défaut | Aucun | Aucun | Aucun | Aucun |
| Cashier | Consultation stock | Aucun droit de mutation | Aucun | Ventes et retours selon permissions attribuées | Consultation |
| Accountant | Aucun droit stock | Aucun | Aucun | Pas de droit ventes par défaut; droits financiers hérités du module Finance | Aucun |
| Coach | Aucun | Aucun | Aucun | Aucun | Aucun |
| Client | Aucun | Aucun | Aucun | Aucun | Aucune donnée administrative |

Le propriétaire effectif est le propriétaire de l'organisation. Les autres
rôles dépendent des permissions de groupe dans l'affectation active à
l'établissement. Les endpoints doivent conserver le filtrage de queryset par
établissement et organisation; une permission de consultation ne doit pas être
considérée comme une permission de modification.

## Contrôles à exécuter

Depuis `backend/` avec son environnement virtuel :

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test --keepdb
```

Les tests externes doivent mocker les adaptateurs. Les vrais tests de
fournisseurs nécessitent un compte et des secrets configurés explicitement;
ils ne font pas partie de la suite standard.
