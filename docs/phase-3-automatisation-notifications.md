# Phase 3 — Automatisation des notifications

## Architecture

La Phase 3 prolonge l’outbox `NotificationDelivery` et la commande existante
`process_notifications`. Les producteurs métier créent des livraisons en
attente dans la même transaction que l’événement métier; le worker existant
traite ensuite les messages et applique les retries et le bail déjà prévus.
Aucun worker Windows supplémentaire n’est introduit.

Les fournisseurs SMTP, Twilio et WhatsApp restent configurés par organisation.
Les préférences d’automatisation et les règles sont rattachées à un
établissement. Les préférences individuelles sont rattachées au dossier client.
La règle d’établissement est désactivée par défaut.

## Événements disponibles

Les événements produits par les services métier sont :

- Abonnement bientôt expiré : détection périodique selon le nombre de jours
  choisi dans la règle.
- Abonnement expiré : transition réelle vers l’état expiré.
- Abonnement renouvelé : activation d’un abonnement lié à un précédent.
- Paiement confirmé : après confirmation comptable et génération du reçu.
- Paiement échoué : uniquement lors de la transition réelle vers l’état `FAILED`.
- Réservation confirmée ou annulée : inscription/désinscription réelle à une
  séance; une promotion depuis la liste d’attente est également confirmée.
- Réservation modifiée : changement de l’horaire de la séance.
- Rappel de séance : détection périodique dans le délai configuré.

Aucun événement de présence ni message promotionnel automatisé n’est créé.
Les notifications d’échec ne sont émises que pour les paiements portant
effectivement cet état; une annulation n’est pas assimilée à un échec.

## Modèles, langues et variables

Chaque modèle est propre à une organisation et à un canal (`EMAIL`, `SMS` ou
`WHATSAPP`). Il comprend un contenu français et un contenu anglais. La langue du
client (`fr` ou `en`) est prioritaire; à défaut, la langue par défaut de
l’établissement est utilisée. Les deux langues ne sont jamais concaténées dans
un même envoi.

Les variables sont interpolées par une expression régulière dédiée; aucun code
ni moteur de template exécutable n’est évalué. Les variables acceptées sont
validées côté serveur selon l’événement :

- Communes : `client_name`, `gym_name`, `establishment_name`.
- Abonnements : `subscription_name`, `subscription_end_date`, `days_remaining`.
- Paiements : `payment_amount`, `payment_currency`, `receipt_reference`.
- Séances : `booking_title`, `booking_date`, `booking_time`.

Les valeurs monétaires sont formatées depuis le montant décimal et la devise
enregistrés sur le paiement, sans conversion ni recalcul historique. Une
variable inconnue dans un modèle est rejetée; une donnée absente au rendu est
remplacée par une chaîne vide.

La prévisualisation FR/EN utilise des données d’exemple et retourne
`is_delivery: false`; elle n’envoie rien. Pour WhatsApp, le nom de modèle
approuvé par Meta doit être renseigné pour chaque langue. Les paramètres envoyés
doivent correspondre, dans le même ordre, aux variables du corps du modèle Meta.
L’acceptation par le fournisseur ne prouve pas la livraison finale.

## Préférences et consentement

Les responsables peuvent, par établissement, activer/désactiver les
automatisations et définir la langue par défaut. Les règles définissent les
événements, les canaux, les modèles et les délais (jours avant expiration ou
minutes avant séance). Les secrets fournisseurs ne sont pas dupliqués.

Dans son espace personnel, un client peut choisir sa langue, ses canaux, les
messages transactionnels, les rappels et les promotions. Les promotions sont
désactivées par défaut; l’activation enregistre un horodatage de consentement et
la désactivation le retire. Les préférences de canal et de messages
transactionnels/rappels sont évaluées séparément des promotions. Aucun
déclencheur promotionnel n’est actuellement proposé.

## Idempotence et états

Chaque événement métier possède une clé déterministe, combinée à l’événement,
au canal et au délai dans une contrainte unique par organisation. Les reprises
ne créent donc pas une seconde livraison pour le même événement et la même
règle. Les règles sont revérifiées juste avant l’envoi : une désactivation du
fournisseur, de l’établissement, de la règle ou du consentement annule une
livraison encore en attente.

Les statuts sont `PENDING`, `PROCESSING`, `ACCEPTED`, `DELIVERED`, `FAILED` et
`CANCELLED`. `SENT` est conservé comme ancien statut pour les lignes déjà
stockées. Le code marque `ACCEPTED` quand le fournisseur accepte la requête.
Aucun webhook de confirmation de livraison n’est inclus; `DELIVERED` n’est donc
pas attribué par cette phase.

## API et permissions

Les routes sont sous `/api/notifications/` :

- `templates/`, `templates/preview/` : gestion et aperçu des modèles.
- `establishment-settings/` : lecture et modification des préférences
  d’établissement.
- `automations/` : gestion des règles.
- `client-preferences/` : lecture et modification des préférences du client
  authentifié uniquement.
- `deliveries/` et `deliveries/{id}/retry/` : historique autorisé et reprise
  par un responsable.

Les routes administratives vérifient `view_notifications` ou
`manage_notifications` et limitent les querysets aux organisations et
établissements autorisés. Le portail client ne reçoit que ses propres
préférences. Les identifiants fournis par le client ne suffisent jamais à
franchir ces contrôles.

## Migration et limites

La migration additive
`notifications.0004_phase3_notification_automation` ajoute les champs de
langue/événement, les préférences et règles, ainsi que l’établissement, le
client, le bail et l’état d’acceptation aux livraisons. Elle conserve les
champs et les lignes historiques, rend le destinataire nullable sans supprimer
les références existantes, et ne modifie ni ne réinitialise la base. Elle n’a
pas été appliquée.

Limites à valider avant activation réelle :

- La commande worker existante doit être lancée et supervisée; son installation
  définitive sous Windows reste hors périmètre.
- Aucun webhook fournisseur ne confirme encore `DELIVERED`.
- La bonne configuration des modèles WhatsApp approuvés et l’alignement de
  leurs paramètres doivent être vérifiés dans Meta.
- Les préférences promotionnelles sont stockées et contrôlées, mais aucun
  événement commercial ni formulaire d’envoi promotionnel n’est fourni.
- SMTP, Twilio et WhatsApp nécessitent une connexion et des comptes externes;
  Twilio/Meta peuvent facturer certains usages.

## Validations manuelles demandées

Après application contrôlée de la migration, valider au minimum :

1. `python manage.py check` et les tests Django ciblés.
2. Les endpoints de modèles, aperçu, règles, réglages d’établissement et
   préférences client avec un propriétaire, un employé autorisé et un utilisateur
   d’une autre organisation.
3. La création idempotente et le respect des préférences/canaux avec les
   adaptateurs simulés.
4. Les transitions métier d’expiration, paiement, réservation et rappels, puis
   les statuts `ACCEPTED`, `FAILED` et `CANCELLED`.
5. ESLint, TypeScript, les tests frontend et le build Next.js.
6. Après revue et configuration explicite des secrets, les tests d’intégration
   réels SMTP/Twilio/WhatsApp dans un environnement contrôlé.
