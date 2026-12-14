# Phase 11.6 — Paramètres et personnalisation

## Audit et réutilisation

Les modèles `OrganizationSettings`, `EstablishmentSettings`, `NotificationPreference` et `ExternalProvider`, leurs serializers, vues, permissions et routes ont été examinés avec les conventions des phases frontend 11.1 à 11.5. La page `/settings` de la Phase 11.1 fournissait déjà le choix de thème local et un espace d’attente; le sélecteur d’établissement de l’en-tête, l’authentification par session/CSRF, le client API et les composants UI partagés sont réutilisés.

Les réglages sont persistés par les endpoints existants. Les seules évolutions backend ajoutent des validations au serializer de réglages établissement (palette hexadécimale, fuseau IANA, images PNG/JPEG/WebP de 2 Mo maximum et 2048 × 2048 pixels maximum) et la suppression après commit de l’ancien fichier remplacé ou supprimé. Aucun champ, modèle, endpoint ou migration n’est ajouté.

## Pages livrées

- `/settings` : thème existant, profil personnel et contexte d’établissement.
- `/settings/organization` : nom, raison sociale, immatriculation, numéro fiscal, coordonnées et adresse de l’organisation propriétaire.
- `/settings/establishments` : établissements consultables, activation/désactivation via les actions Django existantes, changement de contexte via la session, coordonnées, pied de page des reçus et réglage de réservation.
- `/settings/branding` : aperçu, choix/remplacement/suppression du logo et couleurs principales/secondaires par établissement.
- `/settings/regional` : devise opérationnelle XOF, XAF, EUR, USD, GHS ou NGN et fuseau horaire IANA.
- `/settings/notifications` : préférences de canaux propres au compte et liste en lecture seule des fournisseurs accessibles, sans configuration ni exposition de secrets.
- `/settings/security` : changement de mot de passe par Django, informations de compte/dernière connexion et déconnexion.

## Endpoints et permissions

- Organisation : `/api/organizations/`, `/api/organizations/{id}/` et `/api/organizations/{id}/settings/`. Django limite les objets au propriétaire.
- Établissements : `/api/establishments/`, `/api/establishments/{id}/`, `/api/establishments/{id}/settings/` et les actions `/{id}/activate/`, `/{id}/deactivate/`. Le queryset d’accès et `EstablishmentAccessPermission` appliquent les permissions `view_establishment`, `manage_settings` et `manage_establishments` selon l’action.
- Compte : `/api/accounts/{id}/` (profil propre) et `/api/auth/change-password/` (session authentifiée, mot de passe actuel et validateurs Django).
- Préférences et fournisseurs : `/api/notifications/preferences/` est filtré au compte authentifié; `/api/notifications/providers/` est limité aux organisations accessibles. Les champs de configuration fournisseurs restent write-only et les secrets sont refusés par le serializer.
- Déconnexion : `/api/auth/logout/`; le mécanisme de session Django et le CSRF restent inchangés.

Le frontend n’accorde aucun accès supplémentaire : les endpoints Django continuent de vérifier les propriétaires, rôles et affectations d’établissement. Les formulaires sensibles sont conditionnés à ces permissions et les erreurs 403 restent visibles.

## Règles régionales, branding et sécurité

- Une devise et un fuseau sont enregistrés sur les réglages de chaque établissement. Changer la devise ne convertit aucune transaction historique et ne remplace pas sa devise/taux d’origine.
- Les couleurs doivent correspondre à `#RRGGBB`. Le fuseau doit être reconnu par `zoneinfo`.
- Le serveur vérifie le contenu image avec Pillow, son format, ses dimensions et sa taille; le chemin de stockage reste fixé à `establishments/logos/`. Le fichier de marque suit le champ média existant, l’API ne fournit pas de stockage privé dédié aux logos.
- L’ancien fichier est retiré du stockage après validation de la transaction de suppression/remplacement.
- Les couleurs de l’établissement actif s’appliquent aux accents de l’interface et le logo au bloc de marque de la navigation. Les valeurs CSS et le thème clair/sombre ont un fallback existant.
- Les secrets SMS/WhatsApp restent dans l’environnement serveur. Un fournisseur marqué actif n’est pas présenté comme connecté; aucun test réseau ni envoi n’est lancé par cette interface.

## Limites backend relevées

- Les préférences de canal sont enregistrables, mais le worker actuel ne les applique pas lors du traitement des livraisons.
- Le champ `allow_online_booking` est enregistré par Django; l’espace client/réservation doit appliquer ce réglage séparément.
- Les notifications internes n’ont pas de préférence par catégorie dans le modèle.
- Les fournisseurs sont affichés en lecture seule : l’endpoint de création choisit lui-même la première organisation administrable et la page n’invente pas de cible de configuration.
- Le modèle ne persiste pas un établissement par défaut utilisateur, des formats de date/heure/nombre ou une langue personnalisée. Le contexte actif reste une sélection de session; le français et le formatage actuel sont conservés.
- Aucune API ne liste ou ne révoque toutes les sessions utilisateur. La page permet le changement de mot de passe et la déconnexion courante uniquement.
- Le modèle organisation n’expose pas de champ description distinct; seuls ses champs existants sont proposés.

## Tests

Les tests backend ajoutés couvrent l’isolation des réglages entre établissements, les permissions, la devise/fuseau/couleur, le refus des fichiers non-images et trop volumineux, le remplacement/suppression d’un logo, l’isolation des préférences utilisateur et l’absence de secrets dans les réponses fournisseurs. Les tests frontend couvrent les routes API, CSRF multipart, le changement de mot de passe, les préférences et les erreurs 403.

Frontend : `npm run lint` et `npx tsc --noEmit` réussis; 42 tests (7 fichiers) réussis; `npm run build` réussi et 44 routes générées.

Backend (`backend/.venv`) : `manage.py check` réussi, `makemigrations --check --dry-run` indique `No changes detected`, et `manage.py test --keepdb` a exécuté 272 tests réussis (0 échec) en conservant la base de test. Après la dernière correction de permission lecture seule des réglages d’établissement, le test de régression ciblé a également réussi (1 test). Aucun schéma ou volume n’a été réinitialisé.

## Préservation

Aucune dépendance, migration, donnée métier, configuration de base ou volume PostgreSQL n’est modifié par cette phase. Les Phases 1 à 11.5 sont conservées; la Phase 11.7 n’est pas commencée.
