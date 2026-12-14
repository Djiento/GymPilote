# Audit technique de la Phase 3 avant validation

**Date de l’audit :** 14 décembre 2026  
**Périmètre :** code de notifications, producteurs métier, API, worker,
préférences, migration `0004_phase3_notification_automation.py`, configuration
du chiffrement et interfaces Phase 3.

## 1. Résumé général

L’architecture possède de bonnes bases : les événements métier écrivent leurs
livraisons dans la même transaction que l’opération métier, les clés
d’idempotence sont protégées par une contrainte PostgreSQL, les règles sont
réévaluées avant l’envoi, les préférences client sont liées au client
authentifié et les secrets fournisseurs ne sont pas sérialisés.

**Avis : ne pas activer les automatisations en production avant traitement des
risques critiques ci-dessous.** En particulier :

1. Une partie des anciennes livraisons sans établissement est accessible à
   tout membre autorisé de l’organisation et contourne les nouvelles
   préférences.
2. Des rappels de séance déjà en attente ne sont ni annulés ni actualisés
   lorsqu’une séance est annulée ou déplacée.
3. La clé de chiffrement des secrets fournisseurs est dérivée de
   `SECRET_KEY`, dont la compromission a déjà été signalée. Aucune rotation ni
   rechiffrement n’existe.
4. Les déclencheurs programmés dépendent d’un processus externe actif et
   certaines fenêtres temporelles ne sont pas rattrapées.

L’audit est statique : aucune base de données, valeur `.env`, clé ou donnée
fournisseur réelle n’a été lue. La présence et le nombre de secrets chiffrés
dans l’installation actuelle ne peuvent donc pas être confirmés ici.

### Points conformes

- Les événements métier et leurs livraisons sont écrits atomiquement; la
  contrainte d’unicité protège la création concurrente des occurrences.
- Les préférences client sont rattachées au compte authentifié; les
  permissions et filtres d’organisation/établissement sont présents sur les
  principales API d’administration.
- Les secrets fournisseurs sont chiffrés avant stockage et ne sont pas
  renvoyés par les serializers examinés.
- Les variables de modèles sont limitées par événement et ne sont pas
  exécutées comme du code; les montants d’origine sont conservés.
- La migration 0004 ajoute les structures Phase 3 sans supprimer les anciens
  champs de modèles ni convertir les identifiants.

### Anomalies critiques

1. Les livraisons historiques sans établissement/client peuvent être exposées
   au niveau organisation et reprises sans contrôle des préférences.
2. Des rappels de séance en attente restent envoyables après annulation ou
   modification; une nouvelle inscription peut être dédupliquée contre
   l’ancien rappel.
3. La clé de chiffrement dépend de `SECRET_KEY`, dont la compromission a été
   signalée; aucune rotation/rechiffrement n’est implémenté.
4. Le traitement automatisé dépend d’un worker supervisé à déployer; les
   fenêtres temporelles manquées ne sont pas toutes rattrapées.

### Anomalies importantes

- Les rappels d’expiration ne suivent pas le commutateur de préférences
  « Rappels » et les préférences transactionnelles/rappels sont couplées pour
  les rappels de séance.
- Le retrait du consentement efface son horodatage; aucun historique durable
  d’octroi et de retrait n’est conservé.
- `last_error` peut exposer le texte d’une exception technique dans l’API et
  l’historique.
- Les notifications internes et certains historiques legacy ont une portée
  organisationnelle plus large que l’établissement; les appels de test
  fournisseur ne sont pas soumis à un throttle dédié.
- `ACCEPTED` n’est pas une preuve de livraison et aucun callback fournisseur
  ne renseigne `DELIVERED`.

### Anomalies mineures

- La segmentation SMS et les coûts probables ne sont pas estimés.
- La conformité des noms, langues et paramètres des modèles WhatsApp dépend
  encore d’une vérification manuelle auprès de Meta.
- Une règle peut rester active après désactivation ou incompatibilité de son
  modèle, sans signalement explicite à l’administrateur.

Les éléments ci-dessus sont détaillés et référencés dans les sections
correspondantes; leur classement indique la priorité de traitement avant
activation, et non une preuve d’exploitation en production.

## 2. Événements et idempotence

| Événement | Source et identité | Garantie constatée | Risques restant |
|---|---|---|---|
| Expiration dans 7, 3 ou 1 jour | Le worker recherche les abonnements actifs dont `end_date` égale la date locale cible. La clé contient l’abonnement, sa date de fin, le canal et le délai. | Les délais distincts créent des occurrences distinctes; la contrainte unique par organisation empêche deux créations concurrentes de la même occurrence. | Il faut que le worker tourne le jour cible. Une livraison déjà créée n’est pas invalidée si l’abonnement ou ses paramètres changent. Cet événement est classé `TRANSACTIONAL`, et non `REMINDER` : le réglage client « Rappels » ne le bloque pas. |
| Abonnement expiré | Émis lors de la transition réelle par `sync_subscription_statuses`, et aussi recherché par le scheduler pour la date de fin de la veille. Clé stable par abonnement et date de fin. | L’écriture directe de l’événement d’expiration est dans la transaction de changement d’état; les deux chemins partagent une identité dédupliquée. | La commande de synchronisation des états est séparée du worker de notifications. Le rattrapage du scheduler se limite à la date `aujourd’hui - 1`; une panne ou un arrêt durable peut faire manquer cette occurrence. |
| Renouvellement | La notification est associée à l’activation d’un abonnement successeur (`previous_subscription_id`), avec l’identifiant du nouvel abonnement. | Un renouvellement en attente de paiement n’est pas annoncé comme actif; son activation déclenche l’événement. L’identifiant du successeur permet une nouvelle occurrence distincte. | Le renouvellement et son paiement doivent atteindre la transition d’activation prévue. L’événement `RENEWED` inscrit sur l’ancien abonnement n’est pas, à lui seul, un envoi externe. |
| Paiement confirmé | `confirm_payment` confirme le paiement, crée le reçu puis crée l’événement avec la clé `payment:<id>:PAYMENT_CONFIRMED`. | Le service est atomique; seul un paiement `PENDING` peut être confirmé. Le montant et la devise proviennent du paiement historique. | Une erreur d’écriture de l’outbox peut faire échouer et annuler la confirmation métier; c’est cohérent avec une outbox transactionnelle, mais à surveiller opérationnellement. |
| Paiement échoué | `fail_payment` n’accepte que l’état `PENDING`; clé déterministe par paiement et événement. | L’état et la livraison sont écrits dans la même transaction. L’annulation n’est pas assimilée à un échec. | Aucune catégorie de retry différente n’est faite selon le caractère temporaire ou permanent de l’erreur fournisseur. |
| Réservation confirmée / annulée | Clé liée à l’inscription et à `registered_at`; les réinscriptions réinitialisent `registered_at`. | Les confirmations, annulations et réinscriptions peuvent avoir des occurrences séparées; l’inscription métier est atomique avec l’outbox. | Une livraison déjà en cours ne peut plus être retirée par une préférence modifiée après sa vérification initiale. |
| Réservation modifiée | Une modification d’horaire produit un événement avec l’horodatage de mise à jour de la séance comme occurrence. | Des modifications successives ont normalement des clés différentes. | Les rappels précédemment mis en file restent valides aux yeux du worker et peuvent annoncer l’ancien horaire. |
| Rappel de séance | Le scheduler sélectionne les inscriptions `BOOKED` aux séances dans la fenêtre `now < starts_at <= now + lead_minutes`; la clé dépend de l’inscription et de l’horaire de séance. | La contrainte unique empêche deux workers de créer simultanément le même rappel pour le même horaire et délai. | Un rappel en attente n’est pas annulé lors d’une annulation ou modification. Après annulation puis réinscription à la même séance, la clé de rappel ne contient pas `registered_at` : le rappel de la nouvelle inscription peut être supprimé comme doublon de l’ancien. Si le worker manque toute la fenêtre, aucun rappel n’est créé. |

Références : [automation.py:269–305](../backend/notifications/automation.py#L269),
[automation.py:308–450](../backend/notifications/automation.py#L308),
[automation.py:454–505](../backend/notifications/automation.py#L454),
[automation.py:510–584](../backend/notifications/automation.py#L510),
[sessions.py:128–181](../backend/training/services/sessions.py#L128),
[sessions.py:187–205](../backend/training/services/sessions.py#L187),
[sessions.py:218–394](../backend/training/services/sessions.py#L218).

### Concurrence et doublons d’envoi

- `get_or_create` est adossé à la contrainte unique
  `(organization, deduplication_key)`. Cela protège la **création** contre les
  appels simultanés.
- Le worker verrouille la livraison et la passe à `PROCESSING` dans une
  transaction courte. Le jeton de lease est vérifié lors de l’écriture du
  résultat; un second worker ne traite normalement pas simultanément la même
  ligne.
- La garantie est toutefois **au moins une tentative**, pas « exactement une
  livraison » : si le fournisseur accepte le message puis que le processus
  s’arrête avant l’enregistrement de `ACCEPTED`, la lease expirera et un retry
  pourra renvoyer le message. Aucun mécanisme d’idempotence fournisseur n’est
  utilisé.
- La récupération se base sur `updated_at` et une durée configurable. La
  durée par défaut de lease est 120 secondes, mais le délai réseau est lui
  aussi configurable. Si un appel fournisseur dure plus longtemps que la
  lease, un autre worker peut reprendre la ligne pendant le premier appel et
  provoquer un double envoi.

Références : [services.py:47–125](../backend/notifications/services.py#L47),
[process_notifications.py:23–64](../backend/notifications/management/commands/process_notifications.py#L23),
[communications.py:296–347](../backend/notifications/communications.py#L296).

## 3. Traitement des événements métier et transactions

Les appels `queue_*` s’effectuent dans les services métier atomiques :

- Confirmation et échec de paiement : `confirm_payment` et `fail_payment`
  sont atomiques et ajoutent la livraison après la transition comptable;
  la confirmation attend la création du reçu.
- Renouvellement et expiration : les transitions sont enregistrées par
  `_event`; le renouvellement externe est déclenché à l’activation du
  successeur. La synchronisation d’état traite chaque abonnement dans une
  transaction.
- Confirmation, annulation et modification d’inscription/séance : les
  producteurs se trouvent dans des services `@transaction.atomic`.

L’absence de `transaction.on_commit` dans ces chemins **n’est pas en soi un
défaut** : la livraison est écrite dans la même base et la même transaction que
l’événement métier, puis un worker séparé ne voit que les lignes validées.
C’est le comportement attendu d’une outbox transactionnelle. Il ne faut pas
remplacer cette propriété par un callback `on_commit` qui pourrait perdre
l’événement entre le commit métier et l’écriture de l’outbox.

Risques observés :

- La création de la livraison est synchrone dans la transaction métier. Une
  erreur de base de données ou une exception inattendue dans la construction
  du contexte peut annuler l’opération métier. Les erreurs normales de
  template/contexte sont en partie ignorées avec un avertissement; les autres
  erreurs remontent.
- Le worker ne vérifie pas l’état courant de l’inscription ou l’horaire de
  séance avant d’envoyer une livraison déjà en attente. L’annulation ou la
  modification ne rend donc pas transactionnellement obsolète le rappel
  antérieur.
- Le statut d’un abonnement dépend aussi de la commande
  `sync_subscription_statuses`, séparée de `process_notifications`.

Références : [finance/services.py:485–600](../backend/finance/services.py#L485),
[finance/services.py:651–676](../backend/finance/services.py#L651),
[subscriptions/services.py:35–63](../backend/subscriptions/services.py#L35),
[subscriptions/services.py:1113–1158](../backend/subscriptions/services.py#L1113),
[sync_subscription_statuses.py:1–14](../backend/subscriptions/management/commands/sync_subscription_statuses.py#L1).

## 4. Worker et programmation des rappels

`process_notifications` traite l’outbox et appelle `schedule_due_automations`
à chaque passage. La commande fonctionne **une seule fois par défaut**;
`--loop` est nécessaire pour la faire tourner continuellement. Aucun service
Windows, superviseur, cron ou ordonnanceur n’est fourni dans cette phase.
L’exploitation doit donc installer et surveiller explicitement le worker.

Conséquences :

1. Sans worker, les livraisons issues d’événements métier restent en attente;
   les rappels programmés ne sont même pas créés.
2. Les rappels d’expiration utilisent une égalité de date locale; les rappels
   de séance utilisent une fenêtre temporelle. Il n’existe ni table de jobs
   planifiés ni curseur de rattrapage. Une fenêtre entièrement manquée est
   perdue.
3. Le worker ne synchronise pas les états d’abonnement. Il faut planifier
   séparément `manage.py sync_subscription_statuses` si les transitions
   d’expiration/activation doivent être à jour.
4. Les dates d’abonnement utilisent le fuseau de l’établissement via
   `establishment_today`; l’absence de paramètre retombe sur le fuseau Django.
   Les séances sont stockées comme instants et converties au fuseau de
   l’établissement pour le contenu. La validation API du fuseau est présente.
   Une modification du fuseau ou de l’horaire après mise en file ne recompose
   cependant pas les payloads déjà enregistrés.
5. Les erreurs réseau sont retentées avec un délai croissant et un maximum
   d’essais. La lease expirée remet une livraison en échec récupérable si le
   quota le permet. Après le nombre maximal, elle ne revient pas
   automatiquement dans la file.

Références : [process_notifications.py:18–64](../backend/notifications/management/commands/process_notifications.py#L18),
[automation.py:510–584](../backend/notifications/automation.py#L510),
[services.py:108–125](../backend/notifications/services.py#L108),
[dates.py:14–24](../backend/subscriptions/dates.py#L14),
[serializers.py:105–110](../backend/establishments/serializers.py#L105).

## 5. Préférences et consentement

### Points conformes

- Une langue client `fr` ou `en` est prioritaire; une valeur vide utilise la
  langue par défaut de l’établissement. La langue n’est pas combinée dans un
  même message.
- Les canaux sont vérifiés dans la préférence du client et, lorsqu’il existe
  un compte utilisateur lié, dans la préférence utilisateur par canal.
- Une préférence absente permet les messages transactionnels/rappels par
  défaut, mais jamais les messages promotionnels.
- Le consentement promotionnel est exigé par le contrôle backend
  (`promotional_enabled` **et** `promotional_consent_at`). Aucun producteur
  promotionnel n’a été trouvé dans le code Phase 3.
- L’API client ne prend aucun identifiant de client : elle résout le client
  depuis l’utilisateur authentifié. Les tests écrits vérifient l’accès à ses
  propres préférences et le refus d’accès à celles d’un autre client.
- Les rôles par défaut ne donnent pas `manage_notifications` au coach. Les
  rôles caissier/comptable peuvent avoir un accès de lecture, sans gestion.

### Anomalies

**Important — les rappels d’expiration ne respectent pas le commutateur
« Rappels ».** `_queue_subscription` conserve le type par défaut
`TRANSACTIONAL`, alors que seul `BOOKING_REMINDER` est classé `REMINDER`.
Désactiver `reminders_enabled` ne bloque donc pas `SUBSCRIPTION_EXPIRING`.
Inversement, les rappels de séance nécessitent aussi
`transactional_enabled`, ce qui rend les deux préférences dépendantes malgré
leur présentation séparée.

**Important — le retrait efface l’horodatage précédent.** Lorsqu’un client
décoche les promotions, `promotional_consent_at` est remis à `NULL`. Un nouvel
accord remplace ensuite l’ancien horodatage. L’état courant est contrôlé, mais
il n’existe pas d’historique fiable des consentements et retraits, ni de
preuve durable de leur séquence.

**Limite de conformité —** les messages promotionnels ne sont pas générés par
la Phase 3; leur garde est présente mais aucun parcours commercial ne permet
de confirmer le comportement d’une future campagne.

Références : [automation.py:236–252](../backend/notifications/automation.py#L236),
[automation.py:454–505](../backend/notifications/automation.py#L454),
[views.py:370–403](../backend/notifications/views.py#L370),
[models.py:163–187](../backend/notifications/models.py#L163),
[portal-page.tsx:77–143](../frontend/src/features/portal/portal-page.tsx#L77),
[roles.py:117–206](../backend/accounts/roles.py#L117).

## 6. Isolation et permissions des API

### Contrôles présents

- Les vues d’administration requièrent un utilisateur authentifié.
- Les réglages/règles d’établissement s’appuient sur les établissements
  visibles ou gérables par l’utilisateur, puis vérifient l’appartenance du
  modèle à la même organisation.
- Les fournisseurs et modèles sont filtrés au niveau organisation; les
  secrets et configurations de fournisseur ne sont pas renvoyés par les
  serializers d’administration.
- Le client ne peut lire/modifier que sa préférence propre.
- Les chemins de gestion de livraison vérifient `manage_notifications`.

### Anomalies importantes

**1. Historique des livraisons anciennes accessible au niveau organisation.**
`0004` ajoute `establishment` et `client` comme champs nullables, sans
backfill. Pour une livraison sans établissement, le queryset autorise toute
livraison de l’organisation obtenue par `notification_organizations`.
Cette fonction considère une organisation visible dès qu’un utilisateur a
la permission sur l’un de ses établissements. Un caissier ou autre membre
limité à une salle peut donc lister, sans filtre d’établissement, des
livraisons historiques d’autres salles. Le serializer expose notamment
destination, payload et erreur.

**2. Les livraisons héritées contournent les préférences.** Pour une livraison
sans `client`, `event_type` ou `establishment`, `delivery_is_allowed` retourne
`True` immédiatement. Les anciennes lignes PENDING/FAILED peuvent donc être
envoyées sans vérification des préférences client, règles ou configuration
par établissement.

**3. Notifications internes ciblées par organisation, pas par établissement.**
Le endpoint de création vérifie que le destinataire appartient à une
quelconque salle de l’organisation, mais ne relie pas le demandeur et le
destinataire à un établissement commun. Un utilisateur ayant la permission
de gestion dans une salle peut ainsi créer une notification interne adressée
à un membre d’une autre salle de la même organisation. À confirmer si cette
portée organisationnelle est intentionnelle; sinon, l’API doit exiger et
valider l’établissement.

**4. Les erreurs brutes sont sérialisées.** `process_notification_delivery`
stocke `str(exc)` dans `last_error`; le serializer de livraison expose ce
champ et l’interface le rend dans l’historique. Les erreurs fournisseur
normales sont enveloppées dans des messages génériques, mais une exception
inattendue peut contenir des détails techniques. Il faut éviter de traiter
`last_error` comme un message sûr pour l’utilisateur.

**5. Les appels de test fournisseur ne sont pas throttlés dans ces vues.**
Un gestionnaire peut déclencher depuis l’API des appels réels SMTP/SMS/
WhatsApp vers une destination fournie. Ces opérations peuvent entraîner des
frais ou du spam en cas d’abus d’un compte de gestion. Le contrôle
`manage_notifications` existe, mais aucun throttle applicatif dédié n’est
visible ici.

Références : [permissions.py:7–38](../backend/notifications/permissions.py#L7),
[views.py:43–65](../backend/notifications/views.py#L43),
[views.py:178–210](../backend/notifications/views.py#L178),
[views.py:406–448](../backend/notifications/views.py#L406),
[automation.py:274–305](../backend/notifications/automation.py#L274),
[serializers.py:297–325](../backend/notifications/serializers.py#L297),
[services.py:100–105](../backend/notifications/services.py#L100),
[0004_phase3_notification_automation.py:214–235](../backend/notifications/migrations/0004_phase3_notification_automation.py#L214).

## 7. Modèles, variables et canaux

### Points conformes

- Les expressions de variables sont remplacées par une regex dédiée; aucun
  moteur de template ou code n’est évalué.
- Chaque événement possède une liste blanche; les variables inconnues et les
  accolades mal formées sont rejetées. Une valeur de contexte absente devient
  une chaîne vide.
- Les montants utilisent `Decimal` puis le montant et la devise du paiement
  d’origine; aucune conversion historique n’est effectuée.
- Les e-mails utilisent `EmailMessage` avec son contenu texte par défaut
  (pas de corps HTML). L’interpolation brute n’exécute donc pas le HTML
  contenu dans une donnée client.
- L’aperçu utilise des données d’exemple et indique qu’il ne s’agit pas d’un
  envoi.

### Limites importantes ou mineures

- La limite SMS de 1 600 caractères autorise des messages multi-segments;
  le nombre de segments/frais n’est pas calculé ou montré. Les caractères
  Unicode peuvent aussi modifier la segmentation réelle.
- Le corps WhatsApp n’est vérifié qu’au moment de la mise en file après
  rendu; un modèle trop long peut être enregistré, puis ignoré avec un
  avertissement. L’API ne vérifie pas auprès de Meta que le nom, la langue,
  le texte local et les paramètres correspondent réellement au modèle
  approuvé. Le code forme les paramètres en suivant l’ordre des variables
  locales; la correspondance Meta doit être contrôlée manuellement.
- La prévisualisation rend bien FR/EN avec le même remplacement de variables,
  mais ne prévisualise pas complètement l’enveloppe WhatsApp réellement
  envoyée (nom approuvé et composants Meta).
- Modifier le canal ou le type d’événement d’un modèle déjà lié à une règle
  n’invalide pas explicitement cette règle. L’enqueue filtre ensuite les
  modèles incompatibles; une règle active peut rester visible mais ne plus
  produire de messages. L’API de création de règle vérifie cette compatibilité,
  contrairement à la mise à jour du modèle.
- Un modèle désactivé peut rester référencé par une règle active; le
  scheduler l’ignore silencieusement tant que le modèle reste inactif.

Références : [automation.py:113–185](../backend/notifications/automation.py#L113),
[automation.py:195–233](../backend/notifications/automation.py#L195),
[automation.py:350–420](../backend/notifications/automation.py#L350),
[communications.py:334–358](../backend/notifications/communications.py#L334),
[serializers.py:153–186](../backend/notifications/serializers.py#L153),
[serializers.py:250–268](../backend/notifications/serializers.py#L250),
[views.py:233–240](../backend/notifications/views.py#L233).

## 8. Statuts et historique

Les transitions réellement implémentées sont :

```text
PENDING  -> PROCESSING -> ACCEPTED
                       -> FAILED -> PROCESSING (retry)
                       -> CANCELLED (règle/préférences/provider invalides)
PROCESSING expiré       -> FAILED
```

- `ACCEPTED` signifie que l’API fournisseur a accepté la requête; ce n’est
  pas une preuve de livraison.
- Aucun webhook ou callback Twilio/WhatsApp/SMTP n’est présent pour passer
  automatiquement à `DELIVERED`. Aucun code du worker n’écrit ce statut.
- `SENT` est conservé comme ancien statut et n’est pas repris par le worker.
- Les statuts sont mutables sur une seule ligne; aucun journal de transitions
  ni horodatage spécifique de livraison, d’échec ou d’annulation n’est stocké.
- L’interface connaît `DELIVERED` et `SENT`, mais seul un statut réellement
  présent en base peut être affiché. L’administration Django enregistre le
  modèle sans rendre ses champs de statut immuables; un superutilisateur peut
  donc éditer le statut manuellement, sans preuve fournisseur.

Références : [models.py:190–250](../backend/notifications/models.py#L190),
[services.py:47–125](../backend/notifications/services.py#L47),
[process_notifications.py:43–64](../backend/notifications/management/commands/process_notifications.py#L43),
[admin.py:25–31](../backend/notifications/admin.py#L25),
[notification-automation-admin.tsx:370–387](../frontend/src/features/settings/notification-automation-admin.tsx#L370).

## 9. Audit de la migration `0004`

### Constat

- Dépendances explicites vers `clients.0001_initial`,
  `establishments.0005_...` et `notifications.0003_...`; `0005` dépend ensuite
  de `0004`. La chaîne Phase 3 est ordonnée.
- Les opérations ajoutent les champs bilingues, les préférences, règles et
  relations; elles ne suppriment pas les anciens champs `subject`/`body` et
  ne convertissent pas d’identifiants.
- La copie `subject`/`body` vers `subject_fr`/`body_fr` se fait par
  `UPDATE` avec `F()` après création des nouveaux champs. Les colonnes FR
  initiales sont vierges et de longueur/format compatibles avec les champs
  d’origine. L’anglais reste vide, sans traduction artificielle.
- Les relations `NotificationDelivery.establishment` et `.client` restent
  nullables; les anciennes livraisons ne sont pas backfillées.
- `recipient` devient nullable avec `SET_NULL`; les associations présentes
  ne sont pas supprimées.
- Les états `PENDING`, `PROCESSING`, `FAILED`, `CANCELLED` et `SENT` restent
  disponibles; `ACCEPTED` et `DELIVERED` sont ajoutés. Le champ reste un
  `CharField`, sans contrainte DB qui réécrit les anciennes valeurs.
- La contrainte d’unicité des nouvelles règles porte sur une nouvelle table;
  les nouvelles tables de préférences sont également vides avant migration.
  Aucun risque de collision préexistante sur ces nouvelles contraintes n’est
  visible dans le code de migration.

### Précautions et limites de rollback

- La migration ne permet pas de retrouver l’établissement/client des anciennes
  livraisons si ces références ne sont pas disponibles autrement; un
  backfill automatique non vérifié serait dangereux.
- Les modèles historiques ne sont pas automatiquement prêts pour
  l’automatisation bilingue : les champs anglais restent vides et
  `event_type` peut être vide. Il faudra compléter/revoir ces modèles avant
  d’activer des règles.
- Le rollback est techniquement possible, mais reverse la copie de données
  avec un `noop`, puis supprime les champs/tables Phase 3. Les contenus
  français ajoutés, préférences, règles et métadonnées des livraisons seraient
  perdus. Ne pas revenir en arrière après création de données Phase 3 sans
  export spécifique.
- Les données existantes et l’état réellement appliqué des migrations n’ont
  pas été consultés. Aucun décompte de templates, livraisons nulles,
  doublons ou fournisseurs n’est donc certifié.

### Prérequis avant application

1. Sauvegarder PostgreSQL et vérifier que la restauration est possible; stocker
   les éléments de clé séparément et sous contrôle d’accès distinct.
2. Faire un inventaire **en lecture seule** des templates legacy, livraisons
   `PENDING`/`FAILED` sans établissement/client, statuts `SENT`, fournisseurs
   et éventuels secrets chiffrés. Définir leur traitement avant de les rendre
   accessibles au worker Phase 3.
3. Arrêter les anciens workers et éviter un mélange de versions de code
   incompatibles avec les nouvelles colonnes.
4. Prévoir la conversion/révocation des secrets décrite ci-dessous avant
   d’exposer de nouveaux identifiants réels.
5. Appliquer les migrations dans l’ordre prévu seulement après sauvegarde,
   puis vérifier les nouvelles tables/champs et traiter explicitement les
   modèles legacy; ne pas lancer de rollback comme mécanisme de diagnostic.

Références : [0004_phase3_notification_automation.py:7–70](../backend/notifications/migrations/0004_phase3_notification_automation.py#L7),
[0004_phase3_notification_automation.py:71–213](../backend/notifications/migrations/0004_phase3_notification_automation.py#L71),
[0004_phase3_notification_automation.py:214–305](../backend/notifications/migrations/0004_phase3_notification_automation.py#L214),
[0005_alter_messagetemplate_channel.py:7–15](../backend/notifications/migrations/0005_alter_messagetemplate_channel.py#L7).

## 10. `SECRET_KEY`, chiffrement et sauvegardes

### Mécanisme exact

- `_fernet()` dérive une clé Fernet par HMAC-SHA-256 de
  `settings.SECRET_KEY`, avec un contexte fixe propre aux identifiants
  fournisseurs et l’identifiant de version `v1` dans ce contexte.
- `encrypt_credential` chiffre avec Fernet avant stockage dans
  `ExternalProvider.encrypted_credentials`.
- `decrypt_credential` déchiffre avec la même clé et transforme `InvalidToken`,
  erreurs Unicode et formats invalides en `CommunicationProviderError` avec
  un message générique; le token ou le secret n’est pas inclus dans le message.
- Les serializers d’administration n’exposent pas `encrypted_credentials`;
  la configuration générique est write-only et l’API dédiée renvoie un
  indicateur `secret_configured`, pas la valeur.
- Une mise à jour sans nouveau secret tente de déchiffrer l’ancien secret :
  une clé changée rend donc une modification de configuration impossible avec
  une erreur explicite.

### Risques

- Le chiffrement reste **directement dépendant de `SECRET_KEY`**; aucune clé
  indépendante, version de clé par ligne, rotation, commande de
  rechiffrement, MultiFernet ou mode de migration n’existe.
- Le remplacement simple de `SECRET_KEY` rend les secrets fournisseurs
  existants indéchiffrables. Il affecte aussi les mécanismes Django qui
  utilisent cette clé (sessions/signatures), avec reconnexion et invalidation
  possibles à prévoir.
- Le code permet l’existence de credentials chiffrés mais ne permet pas de
  savoir si la base de cette installation en contient. Aucun accès à la base
  n’a été effectué; les tests ne prouvent pas l’état des données réelles.
- Les sauvegardes de base contiennent les ciphertexts. Une copie de la clé
  stockée avec la sauvegarde, ou accessible au même niveau, annule la
  séparation cryptographique. Étant donné la compromission rapportée de
  `SECRET_KEY`, il faut traiter comme potentiellement exposés les credentials
  dont ciphertext et clé auraient pu être accessibles ensemble.
- Les erreurs de déchiffrement sont bien détectées sans révéler le secret,
  mais le worker enregistre tout de même les exceptions inattendues par leur
  texte brut dans `last_error`.

Références : [communications.py:61–87](../backend/notifications/communications.py#L61),
[communications.py:223–290](../backend/notifications/communications.py#L223),
[serializers.py:45–79](../backend/notifications/serializers.py#L45),
[settings.py:11–25](../backend/config/settings.py#L11),
[phase-2-configuration-communications.md:90–101](./phase-2-configuration-communications.md#L90).

### Procédure de rotation recommandée — ne pas remplacer la clé directement

1. Considérer la valeur exposée comme compromise; ne pas la recopier dans un
   ticket, un rapport ou une commande. Suspendre les modifications de
   fournisseurs et les workers le temps de préparer la rotation.
2. Sauvegarder base et configuration dans des emplacements chiffrés et
   séparés; limiter les accès. Inventorier les lignes fournisseurs sans
   afficher leurs valeurs.
3. Ajouter d’abord un mécanisme versionné avec une clé d’encryption
   indépendante de Django `SECRET_KEY` (par exemple une variable de clé
   dédiée, protégée par l’installation Windows), capable de lire l’ancien
   format et d’écrire uniquement le nouveau format.
4. Sous maintenance, déchiffrer chaque valeur avec l’ancienne dérivation et la
   rechiffrer avec la nouvelle clé/version dans une commande contrôlée,
   transactionnelle et vérifiable. Ne jamais journaliser plaintext/ciphertext;
   vérifier nombre de lignes, version et round-trip en mémoire.
5. Vérifier les résultats sans appeler les fournisseurs, puis révoquer et
   remplacer les credentials SMTP/Twilio/Meta chez leurs fournisseurs si
   ceux-ci ont pu être exposés. Enregistrer les nouveaux secrets via l’API
   sécurisée.
6. Après sauvegarde et validation, planifier séparément la rotation Django
   `SECRET_KEY`, anticiper la révocation des sessions/signatures et conserver
   l’ancienne clé uniquement pendant la période de migration/retour arrière,
   dans un coffre distinct. Retirer les anciennes copies de sauvegarde selon
   une politique documentée.

Cette procédure est une recommandation; aucun code de rotation n’est présent
et aucune clé/valeur réelle n’a été consultée ou modifiée.

## 11. Interface et identité visuelle

L’interface Phase 3 réutilise `Button`, les composants `Panel`,
`LoadingState`, `EmptyState` et `ErrorState`, les bordures et surfaces CSS
variables, ainsi que l’accent orange déjà employé dans les paramètres et le
portail client. Aucun changement de thème global ou de couleur principale n’a
été trouvé dans les composants Phase 3 examinés. L’intégration est statiquement
cohérente avec l’interface existante; aucun navigateur ni capture visuelle
n’a été lancé.

Point UX à clarifier, sans incohérence visuelle : l’historique présente
`DELIVERED` comme état possible alors que le code n’a pas encore de callback
qui puisse le confirmer. Les messages d’erreur `last_error` sont également
affichés tels quels; ils devraient être remplacés par des libellés sûrs si le
worker stocke des erreurs techniques.

Références : [notification-automation-admin.tsx:1–30](../frontend/src/features/settings/notification-automation-admin.tsx#L1),
[notification-automation-admin.tsx:360–387](../frontend/src/features/settings/notification-automation-admin.tsx#L360),
[portal-page.tsx:77–143](../frontend/src/features/portal/portal-page.tsx#L77).

## 12. Tests existants et lacunes (lecture seule)

Les tests écrits couvrent le rendu simple sans exécution de code, le rejet
de variables hors liste blanche, l’idempotence d’un événement paiement,
l’utilisation des montants d’origine, les préférences client propres,
l’isolation inter-organisation de certains réglages, la configuration
chiffrée, les leases, les retries et l’absence de traitement concurrent d’une
ligne déjà `PROCESSING`.

Les lacunes qui restent importantes avant activation :

- concurrence réelle à la création d’une même livraison;
- paiement/renouvellement/booking entièrement exécutés avec vérification de
  rollback transactionnel et ligne d’outbox;
- expiration 7/3/1 et expiration manquée/rattrapée avec horloges par
  établissement;
- rappel déjà en attente puis séance modifiée, annulée, ou réservation
  annulée/réinscrite;
- collision de clé entre occurrence d’inscription et délai de rappel;
- permission lecture/retry sur l’historique des anciennes lignes nulles,
  d’un établissement différent et d’un rôle limité;
- historique durable d’octroi/retrait de consentement;
- rejet d’erreurs techniques dans l’API `last_error`;
- compatibilité des règles lorsqu’un modèle existant est modifié/désactivé;
- bascule de clé avec données chiffrées réelles simulées sans appel fournisseur.

Les tests mentionnés sont seulement lus; **aucun n’a été exécuté**.

## 13. Recommandations classées par priorité

### P0 — avant application/activation réelle

1. Traiter les credentials comme potentiellement compromis : définir une
   rotation versionnée indépendante, puis révoquer les vrais secrets après
   rechiffrement; ne pas changer `SECRET_KEY` d’abord.
2. Quarantainer ou restreindre par défaut les anciennes livraisons
   `establishment IS NULL`; ne pas les rendre visibles à tout membre de
   l’organisation ni les envoyer sans déterminer le destinataire et ses
   préférences.
3. À la modification/annulation d’une réservation ou séance, annuler les
   rappels `PENDING` obsolètes; avant l’envoi, vérifier l’état courant et
   l’occurrence/révision du booking.
4. Faire dépendre la clé d’un rappel de l’occurrence d’inscription
   (`registered_at` ou identifiant d’occurrence) et du délai; empêcher
   l’ancienne occurrence de neutraliser une nouvelle réinscription.
5. Déployer un superviseur surveillé pour `process_notifications --loop` et
   planifier distinctement `sync_subscription_statuses`; définir le rattrapage
   des fenêtres ratées.

### P1 — avant validation fonctionnelle

6. Classer explicitement les rappels d’expiration comme `REMINDER` et décider
   si les rappels doivent dépendre de `transactional_enabled`; aligner
   l’interface, le backend et les règles de consentement.
7. Ajouter une fenêtre de consentement immuable (octroi, retrait, source et
   horodatage) au lieu d’effacer l’unique timestamp.
8. Définir l’autorité d’accès aux livraisons legacy et aux notifications
   internes : filtrer par établissement ou rendre explicitement
   organisation-wide avec permission d’organisation dédiée.
9. Ne pas exposer `str(exc)` aux clients; conserver un code/message
   utilisateur sûr et journaliser les détails techniques dans un journal
   à accès restreint, sans credentials.
10. Empêcher la modification du canal/type d’un modèle actif utilisé par des
    règles, ou rendre les règles incompatibles explicitement inactives avec
    une erreur visible.
11. Coupler le timeout externe à la lease et documenter la fenêtre de risque
    de doublon après acceptation distante.

### P2 — avant usage commercial à grande échelle

12. Valider les modèles WhatsApp et leurs langues/paramètres dans Meta et
    rendre le test fournisseur throttlé, journalisé et soumis à une limite
    de destination/fréquence.
13. Ajouter les transitions auditées et callbacks de livraison avant de
    présenter `DELIVERED` comme mesure opérationnelle.
14. Présenter la segmentation et les coûts probables des SMS; prévoir limites
    et quotas de campagne.

## 14. Vérifications manuelles préalables

1. Sur une copie contrôlée de la base, inventorier sans afficher les secrets :
   nombre de fournisseurs avec credentials, anciennes livraisons par statut,
   lignes sans établissement/client, templates legacy et règles existantes.
2. Confirmer les rôles par établissement : owner, manager, cashier, coach et
   client; tenter des GET/PATCH/POST/DELETE sur les endpoints de providers,
   templates, settings, automations, client-preferences et deliveries avec
   des identifiants d’autres salles/organisations.
3. Vérifier qu’un utilisateur d’un établissement ne voit ni ne relance les
   livraisons d’un autre établissement, y compris les anciennes lignes sans
   établissement.
4. Désactiver les préférences de canal, transactionnelles, rappels et
   promotions séparément; vérifier les décisions pour messages transactionnels,
   rappels de séance et rappels d’expiration. Retirer puis redonner un
   consentement et vérifier la preuve conservée.
5. Créer des rappels, puis annuler/déplacer une séance et annuler/réinscrire
   un membre avant le passage worker; vérifier qu’aucun ancien message n’est
   envoyé et que la nouvelle occurrence reçoit son propre rappel.
6. Arrêter le worker avant une fenêtre de rappel, le redémarrer après cette
   fenêtre et vérifier le comportement de rattrapage attendu; vérifier aussi
   le lancement périodique de la synchronisation des abonnements.
7. Injecter uniquement des adaptateurs simulés pour tester retry, lease
   expirée, arrêt après acceptation simulée, concurrence et statuts. Ne pas
   envoyer de vrai SMS, WhatsApp ou e-mail pendant ces vérifications.
8. Tester migration/rollback uniquement sur une copie sauvegardée; confirmer
   que les templates legacy sont complétés en anglais et que les lignes
   anciennes suivent la politique de quarantaine choisie.
9. Réaliser la rotation cryptographique sur des données synthétiques avant
   traitement de credentials réels; ne remplacer la clé Django qu’après une
   procédure compatible et une validation de restauration.
10. Faire une revue navigateur des thèmes clair/sombre et responsive après les
    corrections de comportement, sans modifier l’identité visuelle.

## 15. Confirmation du périmètre de l'audit initial

- **Au cours de l’audit initial, aucun code source, test, configuration ou
  migration n’a été modifié.**
- Le seul fichier créé pour cette intervention est ce rapport d’audit.
- **Aucune migration n’a été appliquée.**
- **Aucun test Django ou frontend, lint, contrôle TypeScript ou build n’a été
  exécuté.**
- **Aucune base de données et aucune valeur `.env` ou secrète n’ont été
  consultées.**
- La Phase 4 n’a pas été commencée.

## 16. Suivi des corrections P0

**Mise à jour : 14 décembre 2026.** Les corrections ciblées relatives à
l’isolation et aux rappels sont implémentées dans le code, mais ne sont pas
encore validées par exécution.

- Les livraisons rattachées à un établissement sont visibles aux utilisateurs
  autorisés pour cet établissement. Les lignes sans établissement sont
  réservées au propriétaire de l’organisation concernée et aux
  superutilisateurs; une permission sur une autre salle ne suffit plus.
- Les livraisons actives dont l’établissement, le client, l’événement,
  l’appartenance client ou l’occurrence de réservation ne sont pas fiables
  reçoivent `quarantined_at` et `quarantine_reason`. Leur statut et leurs
  données historiques sont conservés; le worker et le retry les ignorent.
- Les créations de notifications internes exigent un établissement explicite,
  une permission de gestion dans cet établissement et un destinataire qui en
  est membre actif ou qui en est le propriétaire.
- Les nouvelles livraisons de rappels référencent l’inscription et mémorisent
  l’horodatage de cette occurrence ainsi que l’heure de début de séance. La
  clé de déduplication inclut l’occurrence d’inscription et l’horaire. Une
  clé historique déjà mise en quarantaine ne bloque pas la création
  idempotente d’une nouvelle livraison correctement contextualisée.
- Les modifications/annulations verrouillent la séance avant les inscriptions
  et les livraisons, et annulent les rappels en attente, en échec ou en cours.
  Le worker reprend le même ordre de verrous et vérifie l’état courant avant
  l’envoi; pour cette vérification, le verrou source est gardé pendant l’appel
  fournisseur.
- La migration additive `0006_notification_delivery_booking_safety.py`
  ajoute les métadonnées de quarantaine et les références d’occurrence puis
  met en quarantaine les livraisons actives indéterminables sans modifier
  leurs statuts. Son opération de données bloque volontairement le rollback :
  retirer les champs ferait perdre la quarantaine et pourrait réactiver
  l’envoi des anciennes lignes. Elle n’a pas été appliquée.
- Des tests ciblés ont été ajoutés ou adaptés, mais **aucun test, lint,
  contrôle TypeScript ou build n’a été exécuté**. Arrêter les anciens workers
  avant la migration, puis valider d’abord sur une copie sauvegardée de la
  base.
