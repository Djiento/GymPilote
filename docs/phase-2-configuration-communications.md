# Phase 2 — Configuration des communications

## Architecture et portée

La configuration est partagée au niveau de l'organisation propriétaire, et non
du compte utilisateur ou de chaque établissement. Les établissements d'une
même organisation réutilisent donc les mêmes identifiants fournisseur. Cette
portée correspond à l'installation locale GymPilote : une installation et une
base PostgreSQL par propriétaire.

La phase réutilise `ExternalProvider`, `MessageTemplate` et
`NotificationDelivery`. `ExternalProvider.configuration` ne contient que les
paramètres non secrets. Les secrets résident dans
`ExternalProvider.encrypted_credentials`; le statut, le résultat et la
référence du dernier test sont enregistrés sur le fournisseur. Les fournisseurs
pris en charge par l'écran sont :

| Canal | Adaptateur | Fournisseur |
| --- | --- | --- |
| E-mail | `smtp` | Serveur SMTP choisi par l'organisation |
| SMS | `twilio_sms` | API SMS officielle Twilio |
| WhatsApp | `whatsapp_cloud` | WhatsApp Business Platform / Cloud API de Meta |

Chaque canal a son propre enregistrement et ses propres identifiants, même si
un même fournisseur devait être utilisé pour plusieurs canaux à l'avenir.

## Configuration et utilisation

Accéder à **Paramètres → Notifications**, sélectionner l'organisation si le
compte en voit plusieurs, puis configurer séparément les cartes E-mail, SMS et
WhatsApp. L'enregistrement de la configuration n'envoie aucun message.

- **E-mail** : renseigner le serveur, le port, STARTTLS, SSL/TLS ou une
  connexion sans chiffrement, l'expéditeur et éventuellement l'utilisateur et
  son mot de passe. Sans nom d'utilisateur, l'authentification est facultative.
- **SMS** : renseigner le Account SID, le jeton d'authentification et le numéro
  ou identifiant expéditeur autorisé par Twilio.
- **WhatsApp** : renseigner séparément le jeton d'accès, le Phone Number ID et
  la version de l'API Meta.

Les secrets ne sont jamais préremplis. Un champ vide conserve le secret déjà
enregistré; la case d'effacement le supprime et désactive le canal. Le canal ne
peut être activé que si les paramètres indispensables sont présents.

Les boutons de test déclenchent un envoi réel uniquement après une action
explicite :

- E-mail : message de test à une adresse choisie.
- SMS : texte de test vers un numéro au format international.
- WhatsApp : nom et langue d'un modèle approuvé, envoyé vers un numéro au
  format international. Les modèles avec paramètres peuvent recevoir une liste
  JSON `components`. Un message libre n'est pas utilisé pour ce test.

Le résultat `ACCEPTED` signifie que le fournisseur a accepté la requête; il ne
prouve pas la livraison finale. La date, le résultat et la référence fournisseur
sont gardés sans conserver le destinataire ni le contenu du message de test.
Les erreurs réseau sont indiquées comme échecs et ne sont pas interprétées
comme un test réussi.

## API

- `GET /api/notifications/communications/` : paramètres non secrets des canaux
  des organisations accessibles.
- `PATCH /api/notifications/communications/` : configuration ou activation
  d'un canal. Le secret facultatif est reçu en écriture seule.
- `POST /api/notifications/communications/test/` : envoi volontaire d'un
  message réel et mise à jour du résultat de test.
- `GET /api/notifications/providers/` : reste disponible; le serializer
  n'expose pas la configuration ni le champ chiffré.

Les appels d'écriture utilisent l'authentification par session Django et la
protection CSRF déjà configurée. L'organisation n'est jamais choisie sans
vérification : les identifiants reçus sont recherchés dans le queryset
`notification_organizations` limité à l'utilisateur.

## Permissions

La lecture utilise `view_notifications`. La configuration, l'activation et les
tests réels utilisent `manage_notifications`. Les propriétaires gardent le
contrôle prévu par le helper existant; les autres rôles dépendent de leurs
permissions d'établissement. Les valeurs de configuration visibles ne
contiennent aucun mot de passe ou jeton. L'écran masque les actions sans
remplacer ces contrôles backend.

Les rôles par défaut existants accordent `manage_notifications` au rôle
Responsable. Un rôle personnalisé sans cette permission peut consulter
l'état s'il possède `view_notifications`, mais ne peut pas modifier ni tester.
Les rôles Réceptionniste, Comptable, Coach et Client n'ont pas la configuration
fournisseur par défaut.

## Secrets, sauvegardes et dépendances

`cryptography` / Fernet chiffre le secret avant son stockage dans PostgreSQL.
La clé Fernet est dérivée par HMAC-SHA-256 de `SECRET_KEY`; la clé maîtresse
n'est pas stockée dans la base. Il faut donc conserver une copie protégée de
`SECRET_KEY` avec les sauvegardes PostgreSQL et la restaurer avec la base.
Une modification de `SECRET_KEY` sans rotation préalable rend les identifiants
chiffrés existants indéchiffrables. La rotation de clé n'est pas encore
automatisée. Une clé de développement faible ne protège pas des données
réelles; les installations doivent utiliser une `SECRET_KEY` aléatoire robuste.

La migration additive
`notifications/0003_externalprovider_communication_test_fields.py` ajoute le
stockage du secret chiffré et les champs de résultat de test. Elle ne supprime
ni ne convertit les données existantes et n'a pas été appliquée par Codex.

Aucune dépendance Twilio, Meta ou SMTP payante n'est incluse. Le code HTTP
Twilio et Meta ainsi que le backend SMTP Django sont réutilisés; `cryptography`
est la seule dépendance ajoutée à `backend/requirements.txt`. Twilio facture
selon son offre et les destinations; WhatsApp dépend d'un compte Business,
des règles Meta et de coûts éventuels du fournisseur. GymPilote ne fournit
aucun compte externe.

## Outbox et fonctionnement hors ligne

Le worker existant sait maintenant distribuer les livraisons e-mail via
l'adaptateur SMTP configuré, en plus de Twilio SMS et WhatsApp Cloud API. Les
tentatives, reprises et statuts de livraison restent gérés par
`NotificationDelivery`; les opérations métier locales et l'accès aux
paramètres n'ont pas besoin d'Internet. Au retour de la connexion, le worker
peut reprendre les livraisons en attente selon son mécanisme existant.

Les e-mails de sécurité/invitation utilisent le SMTP configuré de leur
organisation lorsqu'il existe. Les demandes de réinitialisation recherchent
l'organisation du compte; si aucun fournisseur SMTP applicatif n'existe, les
paramètres `EMAIL_*`/backend Django restent un repli de compatibilité. Ces
envois de sécurité demeurent synchrones dans cette phase. Le repli par
variables d'environnement des anciens adaptateurs SMS et WhatsApp est
conservé pour les configurations déjà déployées.

## Limites restantes

- Une réussite de test ne constitue pas un accusé de livraison; aucun webhook
  de statut fournisseur n'est ajouté.
- Les tests WhatsApp nécessitent un modèle approuvé et ne valident pas à eux
  seuls l'éligibilité du compte Meta ou du destinataire.
- Les préférences détaillées par établissement et leur application au routage
  automatique ne sont pas développées ici.
- Les notifications métier automatiques, modèles bilingues et la supervision
  définitive du worker Windows restent hors périmètre.
- Les anciens fournisseurs externes conservent leurs liens de livraisons.
  Les nouveaux réglages d'écran configurent un fournisseur par organisation
  et canal; les enregistrements historiques multiples ne sont pas supprimés.
