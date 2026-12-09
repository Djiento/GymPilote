# Frontend — Phase 11.2

## Pages

- `/clients` : recherche, statuts, pagination, création et archivage; `/clients/[id]` expose l’édition et les historiques par onglet.
- `/subscriptions` : recherche, filtres par statut, pagination, création et actions autorisées (activation manuelle, renouvellement, pause/reprise, suspension/réactivation et annulation).
- `/payments` : liste paginée, création en attente, confirmation espèces après confirmation humaine, annulation, et cycle des demandes de remboursement.
- `/cash` : sessions ouvertes, totaux serveur, mouvements manuels, ouverture et clôture. Le serveur bloque les clôtures qui ne respectent pas ses règles.
- `/attendance` : décision d’accès, pointage d’entrée/sortie et historique paginé.

## API utilisée

Toutes les requêtes passent par `frontend/src/lib/domain-api.ts` et le client commun `frontend/src/lib/api.ts`. Celui-ci conserve les cookies de session same-origin et transmet le CSRF pour les écritures.

Endpoints intégrés :

```text
/api/clients/
/api/clients/{id}/
/api/clients/{id}/archive/
/api/clients/{id}/history/
/api/subscriptions/?client_id={id}
/api/subscriptions/ et /api/subscription-plans/{id}/prices/
/api/subscriptions/{id}/{activate,renew,pause,resume,suspend,reactivate,cancel}/
/api/payments/ et /api/payments/{id}/{confirm,cancel}/
/api/payment-method-configs/?establishment_id={id}
/api/refunds/ et /api/refunds/{id}/{confirm,cancel}/
/api/cash-registers/ et /api/cash-registers/{id}/open/
/api/cash-sessions/?status=OPEN
/api/cash-sessions/{id}/{summary,movements,close}/
/api/attendance/{member-search,check-access,entry,exit,dashboard,member-history}/
/api/attendance/anomalies/?establishment_id={uuid}&start_date={YYYY-MM-DD}&end_date={YYYY-MM-DD}
```

Les montants de caisse, les statuts financiers, les dates d’abonnement et les décisions d’accès viennent de Django. Les paiements externes ne sont pas signalés comme réussis sans intégration fournisseur. Le pointage et les paiements utilisent une clé d’idempotence lorsque le contrat l’accepte ou qu’il est fourni par l’interface.

## Limites de cette livraison

- Aucun fournisseur MTN MoMo, Moov Money ou carte bancaire n’est configuré; ces paiements restent en attente jusqu’à un traitement réel.
- La recherche des paiements se limite à la page chargée : le backend Finance n’expose pas de filtre `search` dans cette liste.
- Les anomalies de présence utilisent maintenant l’endpoint paginé existant, avec filtres de période appliqués par Django. Les filtres de période généraux des paiements et présences restent indisponibles sur leurs listes lorsqu’aucun filtre correspondant n’est fourni par l’API.
- Le montant payé cumulé n’est pas exposé comme agrégat fiable dans le contrat de liste des abonnements; le frontend ne le reconstitue pas en additionnant des paiements.
- La caisse expose les résumés et mouvements de session existants. Un écran supplémentaire d’historique détaillé multi-session et les accès exceptionnels restent à planifier si nécessaire; l’API de pointage exceptionnel ne doit pas être appelée sans parcours et permission dédiés.
- Les commandes métier de souscription et les validations de formulaires restent arbitrées par l’API, qui demeure l’autorité.
- La disponibilité des pages dépend des permissions DRF. Le masquage des actions dans le frontend ne remplace pas les contrôles backend.
- Aucun cache persistant des données privées ni file métier hors ligne n’est ajouté.

## Validation

Commandes depuis `frontend/` :

```bash
npm run lint
npm run typecheck
npm test
npm run build
```

Le build local peut nécessiter un environnement autorisant Next.js à démarrer ses processus enfants TypeScript/Webpack. Le contrôle Django ne requiert pas de base active; les tests Django nécessitent PostgreSQL accessible.
