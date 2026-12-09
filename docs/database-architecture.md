# Architecture de la base de données

## Configuration actuelle

Django utilise PostgreSQL (`django.db.backends.postgresql`) avec les variables
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` et `DB_PORT`. Le port par défaut
est 5432. Le `compose.yaml` de développement démarre PostgreSQL 17, publie le
port seulement sur `127.0.0.1` et persiste les données dans le volume nommé
`gym_pilote_data`. Ce Compose ne constitue pas une configuration de production
Windows.

Ne jamais publier 5432 sur Internet. En production, PostgreSQL doit écouter
sur loopback ou sur une interface strictement filtrée; Django seul s’y
connecte. Les postes LAN et pairs WireGuard accèdent au reverse proxy, pas au
serveur PostgreSQL.

## Identifiants et relations

La plupart des entités métier ont une clé UUID. Certaines tables historiques
ou lignes enfants ont un `BigAutoField`; les deux types coexistent. Les
relations utilisent les clés définies dans les modèles. Il ne faut pas
uniformiser les clés ni dériver leur type de ce document: consulter les
modèles et migrations avant une évolution.

L’organisation est la racine commerciale. Un établissement appartient à une
organisation. Les utilisateurs se rattachent aux établissements par
`EstablishmentMembership`; les clients ont une organisation et peuvent être
associés à plusieurs établissements. Les paiements, abonnements, présences,
stocks et ventes portent explicitement une portée organisation/établissement
selon leur domaine. Les filtres d’accès applicatifs complètent les FK et les
contraintes SQL.

## Migrations

Les migrations historiques se trouvent dans chaque application. Au 7 décembre
2026, les applications métier disposent des migrations listées dans leur
dossier `migrations`; toute mise à jour distribuée doit embarquer toutes les
migrations du code correspondant. Exécuter `makemigrations --check --dry-run`
et `showmigrations` avant livraison. Examiner une migration générée avant
application. Ne pas utiliser `--fake`, ne pas supprimer une migration et ne
pas restaurer une sauvegarde de production dans la base active pour « tester ».

## Contraintes métier notables

- Unicité des codes et slugs d’établissement au sein d’une organisation.
- Unicité d’adhésion utilisateur/établissement et client/établissement.
- Unicité des numéros de souscription, paiement, remboursement, vente et
  commande dans leur périmètre.
- Clés d’idempotence uniques pour paiements, ventes, retours, transferts et
  réceptions lorsqu’elles sont prévues par le modèle.
- Contraintes de quantité positive/non négative, bornes monétaires,
  cohérence des états financiers et dates.
- Index sur les accès fréquents par organisation, établissement, statut et
  date. Voir `Meta.constraints` et `Meta.indexes` des modèles pour la liste de
  référence, car elle évolue avec les migrations.

La cartographie ERD synthétique est dans [data-model.md](data-model.md). Elle
ne reproduit pas chaque colonne et table d’audit; les modèles et migrations
restent la source d’autorité.
