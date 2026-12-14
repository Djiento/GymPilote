# GymPilote — frontend

Interface Next.js App Router en TypeScript strict. L’authentification repose
sur la session Django; le frontend n’émet ni JWT ni jeton persistant.

## Démarrage local

1. Démarrer Django sur `http://127.0.0.1:8000`.
2. Dans ce dossier, lancer `npm install` puis `npm run dev`.
3. Ouvrir `http://localhost:3000`.

### Premier compte propriétaire

Après les migrations, ouvrir `http://localhost:3000/first-install`. Saisir le
nom complet, une adresse e-mail personnelle, un mot de passe conforme aux règles
Django, le nom de l’organisation et celui du premier établissement. La création
ouvre la session Django et redirige vers `/dashboard`. Conserver ces identifiants
dans un gestionnaire de mots de passe. Les connexions suivantes se font sur
`/login`.

Quand une organisation propriétaire existe déjà, `/first-install` redirige
vers `/login`; l’API refuse également toute nouvelle création. Le détail de la
procédure et les routes est dans
[`docs/authentication.md`](../docs/authentication.md).

Next.js transmet `/api/*` à Django au moyen d’une rewrite de même origine. La
cible par défaut est `http://127.0.0.1:8000`; définir `BACKEND_ORIGIN` avant
`npm run dev` si Django écoute sur une autre adresse. Si Next.js doit relayer
les appels API dans un build de production, définir aussi la variable avant
`npm run build`. En production derrière le reverse proxy prévu, celui-ci route
directement `/api/` vers Django.

`BACKEND_ORIGIN` doit contenir uniquement l’origine (schéma, hôte et port),
sans suffixe `/api` ni chemin : `http://127.0.0.1:8000`. Les endpoints Django
utilisent un slash final. La configuration Next conserve ces chemins pour le
proxy afin d’éviter la boucle de redirection entre la normalisation des URL de
Next et `APPEND_SLASH` de Django. Après toute modification de `next.config.ts`
ou de `BACKEND_ORIGIN`, redémarrer `npm run dev`.

## Commandes

```bash
npm run lint
npm run typecheck
npm test
npm run build
npm run start -- --hostname 0.0.0.0 --port 3000
```

Le build de production utilise Webpack avec `@tailwindcss/postcss` pour
produire les classes Tailwind v4. La commande PowerShell et le routage API en
production sont documentés dans [`docs/frontend-architecture.md`](../docs/frontend-architecture.md).

Les appels API et la gestion CSRF se trouvent dans `src/lib/api.ts`. La
configuration de proxy et les règles de déploiement sont détaillées dans
[`docs/frontend-architecture.md`](../docs/frontend-architecture.md).

## Modules métier Phase 11.2

Les pages Clients, Abonnements, Paiements, Caisse et Présences utilisent le
client typé `src/lib/domain-api.ts`. Les opérations passent par les endpoints
DRF existants; l’API reste responsable des autorisations, des états financiers,
des dates et des montants. Les historiques du client filtrent les endpoints
existants par `client_id`.

Les paiements Mobile Money et carte restent en attente lorsqu’aucun fournisseur
de paiement n’est configuré. La confirmation d’un remboursement ou d’espèces
requiert une confirmation explicite par un utilisateur autorisé. Les résumés de
caisse et les décisions de contrôle d’accès sont lus depuis Django.

Les endpoints intégrés et les limites connues sont détaillés dans
[`docs/frontend-phase-11.2.md`](../docs/frontend-phase-11.2.md).

## Modules métier Phase 11.3

Les interfaces coachs, entraînements et nutrition utilisent les endpoints
existants du domaine `/api/training/`. Les fiches coach, l’édition structurée
des programmes sportifs, les historiques paginés et l’adhérence calculée par le
backend sont documentés avec leurs limites dans
[`docs/frontend-phase-11.3.md`](../docs/frontend-phase-11.3.md).

La fiche coach présente aussi les programmes et séances présents dans les pages
retournées par Django, en signalant qu’elles ne forment pas nécessairement un
historique complet. L’édition d’un modèle nutritionnel transmet sa composition
imbriquée au PATCH existant; Django versionne le modèle et conserve les snapshots
déjà attribués. Les endpoints et limites de données ou d’audit consultable sont
décrits dans le document de Phase 11.3.

## Module métier Phase 11.4

Les écrans de stocks, fournisseurs, approvisionnements, ventes, notifications et rapports utilisent les endpoints Django présents et les actions métier dédiées. Les pages et leurs limites d’API sont détaillées dans [`docs/frontend-phase-11.4.md`](../docs/frontend-phase-11.4.md).
