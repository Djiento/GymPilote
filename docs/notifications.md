# Phase 8 — Notifications

Les notifications internes sont locales et isolées par destinataire.

Les canaux externes utilisent `ExternalProvider`, `MessageTemplate` et `NotificationDelivery`.
La configuration administrable de l'e-mail SMTP, de Twilio SMS et de WhatsApp
Cloud API est partagée par organisation. Les secrets sont chiffrés dans
`ExternalProvider.encrypted_credentials` et ne sont jamais retournés par l'API
ou l'administration Django.

Les livraisons sont différées, avec tentatives, prochain essai, erreurs et clé d'antidoublon.
La connexion Internet ou un fournisseur externe ne doit jamais bloquer les opérations métier locales.

## Adaptateurs externes et fonctionnement hors ligne

Les adaptateurs `smtp`, `twilio_sms` et `whatsapp_cloud` réutilisent ces mêmes
modèles. Les secrets configurés dans l'application sont chiffrés au repos et
séparés de la configuration non secrète. Les fournisseurs préconfigurés par
environnement restent disponibles comme repli de compatibilité pour SMS et
WhatsApp.

Variables facultatives de compatibilité :

- `GYMPILOTE_TWILIO_ACCOUNT_SID`, `GYMPILOTE_TWILIO_AUTH_TOKEN` et
  `GYMPILOTE_TWILIO_FROM_NUMBER` pour l'API SMS officielle Twilio.
- `GYMPILOTE_WHATSAPP_ACCESS_TOKEN`,
  `GYMPILOTE_WHATSAPP_PHONE_NUMBER_ID` et éventuellement
  `GYMPILOTE_WHATSAPP_API_VERSION` (par défaut `v23.0`) pour WhatsApp Business
  Platform / Cloud API de Meta.
- `GYMPILOTE_NOTIFICATION_TIMEOUT` fixe le délai réseau en secondes (10 par
  défaut).

Pour WhatsApp, `MessageTemplate.code` doit être le nom d'un modèle approuvé par
Meta. Le payload facultatif `language` choisit la langue (par défaut `fr`) et
`components` fournit les paramètres du modèle. Le destinataire doit être au
format international accepté par le fournisseur. Twilio peut entraîner des
frais; l'accès à WhatsApp Cloud API dépend de la configuration et des règles
commerciales de Meta. Aucun compte externe n'est fourni ou activé par GymPilote.

L'interface de configuration et les actions de test sont décrites dans
[`phase-2-configuration-communications.md`](./phase-2-configuration-communications.md).

Le traitement marque une livraison `PROCESSING` dans une courte transaction,
puis appelle le fournisseur hors transaction. Une erreur réseau/configuration
est conservée dans `last_error` et produit un nouvel essai différé avec délai
croissant, dans la limite de `max_attempts`. Les processus arrêtés en plein
traitement sont récupérés après expiration de leur bail (120 secondes par
défaut). Les livraisons ayant atteint `max_attempts` restent identifiables en
`FAILED` et ne sont pas relancées automatiquement.

Pour activer la reprise périodique, lancer depuis `backend/` :

```bash
.venv/bin/python manage.py process_notifications --loop --interval 30 --batch-size 100
```

Sans `--loop`, la commande traite un seul lot puis quitte, ce qui convient à un
planificateur. Sous Windows, configurer cette commande comme tâche au démarrage
avec redémarrage automatique en cas d'arrêt, et conserver la sortie standard
et d'erreur dans les journaux du service. Le processus se connecte uniquement
à PostgreSQL local; les opérations métier restent indépendantes de sa présence.
Au retour d'Internet, il reprend les livraisons échues. L'arrêt du worker ne
supprime pas la file locale. Les notifications internes ne dépendent pas de
cette file ni d'Internet.

Commande équivalente dans PowerShell avec l'interpréteur du déploiement Windows :

```powershell
.\.venv\Scripts\python.exe manage.py process_notifications --loop --interval 30 --batch-size 100
```

Une réponse fournisseur peut être perdue après acceptation du message. Comme
les API SMS/WhatsApp ne partagent pas une transaction atomique avec PostgreSQL,
une interruption exactement à ce moment présente un risque résiduel de doublon
lors de la reprise d'un bail expiré. Les doublons dus aux appels concurrents
normaux sont empêchés par le verrouillage et l'état de livraison; une garantie
mathématique « exactement une fois » n'est pas possible pour ce cas de panne
sans mécanisme d'idempotence garanti par le fournisseur.

Les tests standard simulent les adaptateurs et n'émettent aucun vrai message.
L'implémentation des appels officiels ne prouve pas qu'un compte fournisseur,
un numéro expéditeur, un modèle WhatsApp ou une livraison réelle a été activé
et vérifié.

## Automatisations bilingues

La Phase 3 ajoute des modèles FR/EN, des règles par établissement, les
préférences de communication des clients et l’historique des livraisons.
L’acceptation d’une requête par un fournisseur est désormais distincte d’une
livraison confirmée : le statut utilisé est `ACCEPTED`; `DELIVERED` attend une
confirmation fournisseur. Les détails d’événements, de variables, de
permissions, de migration et de limitations sont dans
[`phase-3-automatisation-notifications.md`](./phase-3-automatisation-notifications.md).
