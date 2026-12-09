# Contrat OpenAPI

Le backend expose un schéma généré à l'exécution depuis les URLconf Django et
les vues DRF, ainsi que deux interfaces interactives :

- JSON : `GET /api/schema/`
- Swagger UI : `/api/docs/swagger/`
- ReDoc : `/api/docs/redoc/`

Ces routes sont accessibles en développement aux utilisateurs authentifiés.
En production, elles exigent un utilisateur `is_staff`; elles ne sont jamais
publiques. Le schéma ne contient pas de secrets. Il décrit les opérations
réelles connues du routeur, mais plusieurs actions personnalisées héritent
encore du serializer général de leur vue. Les contrats annotés explicitement
sont listés dans [api-audit.md](./api-audit.md); lire le code des autres actions
avant de considérer leur payload comme un contrat définitif.

## Implémentation

Le projet utilise `drf-yasg==1.21.18`, compatible avec Django 5.2, DRF 3.13+
et Python 3.10+ selon ses métadonnées publiées. Cette bibliothèque génère
Swagger/OpenAPI 2.0 et fournit Swagger UI et ReDoc. Les dépendances DRF
`inflection` et `uritemplate` sont également installées dans l'environnement;
le générateur de schéma natif DRF est cependant déprécié dans la documentation
DRF. `drf-spectacular` n'est pas utilisé car sa version vérifiée ne déclare pas
DRF 3.18 dans sa plage testée.

Le schéma est validé par `swagger-spec-validator` au moment de la génération.
Un inspecteur ajuste les champs chaîne read-only à valeur vide afin de produire
un schéma conforme, et les identifiants d'opération incluent chemin et méthode
pour éviter les collisions.

## Authentification et CSRF

L'API utilise les sessions Django. L'interface de documentation n'est pas une
autorisation implicite pour les opérations documentées. Les écritures depuis
un client web doivent envoyer le cookie de session et le token CSRF dans
`X-CSRFToken`; voir [authentication.md](./authentication.md).

## Validation

Depuis `backend/` et l'environnement virtuel :

```bash
python manage.py test accounts.tests.AccountsAPITests.test_openapi_schema_and_documentation_access --keepdb
```

Le test demande le schéma au serveur Django, vérifie la réponse OpenAPI 2.0,
les routes API attendues, l'unicité des `operationId`, les champs en lecture
seule, les contrats des actions de vente et de réception d'achat, l'accès aux
deux UIs et le contrôle d'accès anonyme/personnel. La validation du schéma est
aussi activée sur la vue de génération. La suite complète PostgreSQL a exécuté
251 tests avec `--keepdb` (0 échec) le 7 décembre 2026.

## Limites

Le schéma compte les chemins logiques et opérations HTTP, en regroupant les
variantes de format DRF. Le dernier inventaire compte 220 chemins et 309
opérations. Ce nombre ne certifie pas que chaque serializer d'action, réponse
d'erreur ou règle objet est exhaustivement annoté. Voir [api-audit.md](./api-audit.md)
pour le relevé par route et les lacunes restant à auditer.

Les corrections récentes rendent les champs de statut d'inventaire, quantité
théorique d'inventaire, prix et montants calculés de vente read-only dans les
serializers et le schéma. Les lignes imbriquées des ventes, retours, transferts
et inventaires n'acceptent pas la relation vers leur objet parent. Les actions
de finalisation/annulation de vente, approbation de retour et réception d'achat
ont des serializers de requête dédiés. Plusieurs autres actions métier restent
documentées avec un serializer générique; consulter la section « Réserves
restantes » de `api-audit.md` avant de traiter ces actions comme un contrat
frontend complet.
