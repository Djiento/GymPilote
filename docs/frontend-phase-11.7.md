# Phase 11.7 — Portail client

## Architecture et authentification

Le portail est une zone distincte de l’interface d’administration, servie par Next.js App Router sous `/portal`. Il réutilise le client API, les sessions Django, les cookies HttpOnly, le mécanisme CSRF, React Query et le thème déjà présents. Aucun jeton d’authentification n’est stocké dans `localStorage`. La connexion redirige les comptes ayant uniquement le rôle client vers `/portal`; l’interface d’administration les renvoie vers leur espace client.

Un compte client doit être lié à une fiche `Client` par la relation `Client.user`. Le personnel autorisé déclenche l’invitation depuis le dossier client. L’API vérifie l’accès à l’établissement, l’état actif du dossier, l’adresse email et l’unicité de la fiche à cette adresse dans l’établissement. L’invitation est un `StaffInvitation` existant avec le rôle `CLIENT`; à son acceptation, Django associe le compte à l’unique fiche admissible de même email, organisation et établissement. Aucun auto-rattachement par numéro de téléphone, inscription libre ou OTP fictif n’est ajouté. L’envoi effectif du lien dépend du mécanisme de notification configuré côté serveur.

## Routes et fonctionnalités

- `/portal` : identité, abonnement actif, jours restants calculés par Django, paiements récents, présences récentes, prochaines séances réservées ou en liste d’attente, résumé d’entraînement et notifications non lues.
- `/portal/dashboard` : alias en redirection serveur vers `/portal`; aucun appel API ni rendu dupliqué.
- `/portal/subscription` : historique d’abonnements, états, devise, suspension et date de fin.
- `/portal/payments` : paiements et remboursements personnels, montants affichés séparément avec leur code de devise.
- `/portal/attendance` : historique personnel des présences.
- `/portal/training` : programmes attribués et journaux d’entraînement en lecture seule.
- `/portal/nutrition` : programmes attribués et journal alimentaire personnel en lecture seule.
- `/portal/bookings` : séances disponibles et inscriptions personnelles; réserver ou annuler passe par le service métier existant, dont la réponse détermine l’état affiché.
- `/portal/notifications` : notifications destinées au compte connecté et action existante de marquage comme lu.
- `/portal/profile` : consultation et mise à jour des seuls champs personnels autorisés; l’identifiant, le rôle, les liens de compte, le statut et les rattachements ne sont pas modifiables.

La navigation mobile est propre au portail. Les pages comprennent des états de chargement, d’erreur, vides et la pagination retournée par DRF. Les actions de réservation sont désactivées durant la requête et demandent confirmation avant annulation.

## Endpoints

Les endpoints ajoutés sous `/api/portal/` sont :

- `GET /dashboard/`, `GET/PATCH /profile/`. Le tableau de bord étendu inclut les prochaines inscriptions aux séances et un résumé des affectations/journaux d’entraînement du dossier connecté.
- `GET /subscriptions/` et `GET /subscriptions/{uuid}/`;
- `GET /payments/` et `GET /payments/{uuid}/`;
- `GET /attendance/`;
- `GET /training/assignments/`, `GET /training/workouts/`;
- `GET /nutrition/assignments/`, `GET /nutrition/diary/`;
- `GET /bookings/`, `POST /bookings/create/`, `POST /bookings/{session_uuid}/cancel/`.

L’invitation utilise `POST /api/clients/{uuid}/portal-invitation/`, et l’acceptation réutilise l’endpoint d’invitation de compte déjà existant. Les notifications et le marquage comme lu réutilisent les endpoints notification préexistants.

## Isolation et permissions

Toutes les ressources privées du portail sont résolues à partir de `request.user` puis de son dossier `Client` lié. Les listes et détails sont filtrés côté serveur sur cette fiche; aucun `client_id` fourni par le navigateur n’est accepté. Un utilisateur authentifié sans fiche liée est refusé. Les détails d’un autre client ne sont pas trouvés dans le queryset personnel. Les réservations sont limitées aux établissements actifs reliés au client et sont exécutées par le service Django existant. L’invitation exige les permissions de gestion client/affectation de rôle du backend. Cette isolation ne dépend donc pas du masquage de liens frontend.

L’accès au portail exige également une membership active au rôle `CLIENT` sur un établissement actif auquel le dossier `Client` est effectivement lié. Les utilisateurs peuvent cumuler plusieurs rôles sur différents établissements; aucun rôle n’est accepté depuis le frontend. Une membership personnelle `CLIENT` peut donc coexister avec des responsabilités de personnel tant que les endpoints administratifs continuent d’appliquer leurs propres permissions.

## PWA, cache et appareil partagé

Le dépôt contient un manifeste PWA mais pas de service worker. Le portail ne promet donc pas de fonctionnement hors ligne et n’ajoute aucune mise en cache persistante des réponses personnelles. Les requêtes API utilisent `cache: "no-store"`; React Query conserve uniquement son cache en mémoire. La déconnexion vide le cache React Query afin d’éviter de laisser visibles les données du compte précédent sur un appareil partagé. Les sessions et la protection CSRF existantes restent en vigueur.

## Limites connues

- Il n’existe pas de paiement en ligne ni de renouvellement d’abonnement depuis le portail; le client doit contacter l’accueil.
- Le portail ne peut pas initier de saisie de séance d’entraînement ou de repas: les endpoints employés exposent les affectations et journaux personnels en lecture seule pour cette fonctionnalité.
- Les réservations disponibles sont les séances d’entraînement existantes, pas un calendrier générique d’activités. Capacité, liste d’attente et annulation restent gouvernées par le backend.
- L’avatar existant est consultable lorsqu’il est présent; aucun téléversement ou stockage privé dédié n’a été ajouté.
- Les notifications envoyées et leur livraison dépendent des fournisseurs et workers déjà configurés; l’invitation ne prétend pas qu’un email est livré avant confirmation du serveur.
- Il n’y a pas de révocation des autres sessions ni de synchronisation hors ligne.

## Tests et validations

Les tests backend ajoutés vérifient le refus des accès anonymes/non liés, l’exigence du rôle client sur un établissement lié, l’allowlist des champs du profil, l’isolation entre deux dossiers pour abonnements, paiements, présences, entraînements, nutrition et notifications, le flux de réservation/liste d’attente, les prochaines séances du tableau de bord et le rattachement lors de l’acceptation d’une invitation. Les tests frontend couvrent le client API, les champs du tableau de bord et l’état vide/chargement du tableau de bord.

Résultats d’exécution à renseigner après validation complète de cette phase.
