# Architecture du frontend GymPilote

## État de la fondation

Le frontend utilise Next.js App Router, React, TypeScript strict, Tailwind CSS,
TanStack Query et les dépendances déjà présentes dans `frontend/package.json`.
Les primitives UI suivent la configuration shadcn/ui (`components.json`) et
utilisent Lucide, CVA et les utilitaires `clsx`/`tailwind-merge`. Les formulaires
de connexion utilisent React Hook Form et Zod.

## Développement et accès API

Le navigateur appelle `/api/` sur la même origine. En développement, Next.js
transmet ce chemin au backend avec une rewrite; la cible par défaut est
`http://127.0.0.1:8000`. Définir `BACKEND_ORIGIN` avant `npm run dev` si Django
écoute ailleurs. Les rewrites de production sont générées au build; définir
`BACKEND_ORIGIN` avant `npm run build` si Next.js doit lui-même relayer `/api/`.
En production derrière le reverse proxy prévu, router `/` vers Next.js et
`/api/` ainsi que `/admin/` vers Django selon la documentation de déploiement.
Aucune origine CORS globale n’est activée.

Le build de production utilise Webpack (`next build --webpack`) avec
`@tailwindcss/postcss` afin de compiler entièrement Tailwind v4. Le diagnostic
dans l’environnement WSL2/Codex a distingué deux causes : le loader CSS
Turbopack échoue quand le système refuse son ouverture de port local
(`Operation not permitted`); le premier essai Webpack n’avait pas de plugin
PostCSS Tailwind et laissait donc les directives brutes dans le CSS. Le plugin
v4.3.3 a été ajouté et le build Webpack a ensuite produit les classes
utilitaires attendues. Le script `npm run build` fixe désormais ce chemin.
L’erreur de port reste une limite de l’exécution Turbopack dans ce contexte;
elle ne bloque plus le build de production configuré.

Le client commun se trouve dans `src/lib/api.ts`: il envoie les cookies avec
`credentials: "same-origin"`, récupère le token via `/api/auth/csrf/` avant une
écriture et conserve ce token uniquement en mémoire. Le token est ajouté à
`X-CSRFToken`; les erreurs HTTP et réseau sont converties en `ApiError`.
L’authentification reste une session Django HttpOnly, sans JWT ni jeton dans le
stockage persistant du navigateur.

Après connexion, `/api/auth/me/` recharge le profil complet. Les permissions et
établissements affichés viennent de cette réponse. Le sélecteur utilise le
véritable endpoint `/api/auth/active-establishment/`; les contrôles visuels ne
remplacent pas les permissions côté Django.

## Répertoires

- `src/app/`: routes publiques, privées, pages d’erreur et manifest PWA.
- `src/components/`: navigation, shell et composants réutilisables.
- `src/features/`: réservé aux fonctionnalités métier à venir.
- `src/hooks/`: état de session.
- `src/lib/`: client API, permissions et utilitaires UI.
- `src/providers/`: TanStack Query, thème et notifications toast.
- `src/types/`: contrats frontend de l’utilisateur et de la pagination.

## Pages livrées et limites

Connexion, tableau de bord de fondation, profil en lecture seule, préférences
d’apparence, pages 403/404 et navigation vers les modules principaux sont
présents. Les indicateurs du tableau de bord et les modules métier restent des
états vides identifiés; aucun chiffre fictif n’est présenté comme réel. Les
paramètres métier ne prétendent pas être persistés.

Le manifest et une icône vectorielle sont fournis. Aucun service worker ne met
en cache les réponses privées. La PWA n’ajoute donc ni cache sensible ni
synchronisation hors ligne.

## Vérifications

Depuis `frontend/`:

```bash
npm run lint
npm run typecheck
npm test
npm run build
npm run start -- --hostname 0.0.0.0 --port 3000
```

Pour un build et un démarrage depuis PowerShell Windows, depuis le dossier
`frontend` (Node.js installé et `npm install` déjà exécuté):

```powershell
$env:BACKEND_ORIGIN = "http://127.0.0.1:8000"
npm run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm run start -- --hostname 0.0.0.0 --port 3000
```

En production, définir `BACKEND_ORIGIN` selon le serveur Django si les appels
API traversent le proxy Next.js. Si le reverse proxy envoie directement
`/api/` à Django, le navigateur conserve l’origine unique de GymPilote.

Depuis `backend/`, contrôler aussi `python manage.py check`.

La validation de cette livraison a exécuté ESLint, TypeScript et 10 tests
frontend, puis un build Webpack de production. Le serveur de production a
répondu HTTP 200 pour la connexion, le tableau de bord, le profil, les
paramètres, la page 403 et le manifest; un chemin inconnu a répondu HTTP 404.
`python manage.py check` passe. `python manage.py test --keepdb` a trouvé les
251 tests backend, mais PostgreSQL ne répondait pas dans cet environnement;
la suite ne s’est donc pas lancée. Aucun modèle ni migration n’a été modifié.
