# Présences et contrôle d'accès

Le module `attendance` suit les visites physiques et décide si un membre peut
entrer. Le backend Django est l'unique autorité de décision; aucune règle
d'accès ne doit être reproduite dans le frontend.

## Données et audit

- `Attendance` représente une visite : organisation, établissement, client,
  abonnement retenu, heures d'entrée/sortie, statut, méthode, agents et
  indicateur/motif d'accès exceptionnel.
- `AccessAttempt` conserve chaque vérification et chaque demande d'entrée,
  acceptée ou refusée. Les motifs sont des codes stables accompagnés d'un
  message français. Le journal ne stocke ni mot de passe, ni jeton, ni
  information financière.
- `AccessPolicy` configure les règles propres à un établissement.
- `AttendanceEvent` conserve les événements d'entrée, sortie, correction et
  annulation avec les anciennes/nouvelles valeurs.

Les identifiants sont des UUID. L'historique ne peut pas être supprimé par les
modèles, leurs gestionnaires ORM ou l'interface d'administration. Une
annulation est logique (`CANCELLED`) et une correction administrative exige un
motif et produit un événement d'audit.

La base interdit plusieurs présences `PRESENT` du même membre dans le même
établissement, une sortie avant l'entrée, et une présence `COMPLETED` sans
sortie.

## Décision d'accès

`AccessControlService.evaluate()` réutilise `subscriptions.services.subscription_for_access()`.
Un accès ordinaire requiert :

1. Une organisation et un établissement actifs.
2. Un membre actif, non bloqué, appartenant à l'organisation et rattaché à
   l'établissement ou autorisé par le lien d'établissement d'un abonnement.
3. Un abonnement actif à la date locale de l'établissement, non expiré,
   non suspendu/annulé, sans pause ouverte et autorisant cet établissement.
4. Aucune présence déjà ouverte, puis le respect des plages horaires, de la
   fréquence quotidienne et du délai minimal configurés.

Une demande refusée crée une tentative `DENIED`, mais jamais de présence.
`POST /api/attendance/check-access/` effectue cette vérification sans créer de
présence. Les dates sont enregistrées avec fuseau (`USE_TZ=True`) et les
journées de rapport sont calculées dans le fuseau configuré sur l'établissement.

Un accès exceptionnel n'est pas une modification d'abonnement ou un paiement.
Il doit être activé par la politique et requiert la permission
`allow_exceptional_entry`. Le motif est obligatoire par défaut; la politique
peut explicitement le rendre facultatif. Un accès exceptionnel ne contourne
jamais un membre bloqué/inactif, une présence déjà ouverte, les heures
d'ouverture ou une erreur de configuration. L'accès reste identifié comme
exceptionnel dans la présence et la tentative.

## Entrées, sorties et idempotence

`POST /api/attendance/entry/` exige un `idempotency_key` par opération. Une
répétition avec le même établissement, membre, méthode et contenu renvoie le
même résultat avec `idempotent_replay: true`; réutiliser la clé pour un autre
contenu est une erreur. Après une sortie, une nouvelle visite légitime utilise
une nouvelle clé.

La création verrouille la ligne du membre et est transactionnelle. La
contrainte unique partielle PostgreSQL protège en complément contre deux
présences ouvertes. `POST /api/attendance/exit/` clôt la présence ouverte; il
ne crée jamais de sortie artificielle. Les présences longues restent ouvertes
et apparaissent dans les anomalies jusqu'à une sortie ou une correction
justifiée.

## Permissions et périmètre

Les propriétaires et superutilisateurs suivent le mécanisme de permission
commun du projet; les employés doivent disposer de la permission Django
correspondante dans l'établissement demandé.

- `view_attendance` : historique, présence actuelle et recherche accueil.
- `register_attendance_entry`, `register_attendance_exit` : entrée et sortie.
- `check_attendance_access` : vérification non mutante (avec journalisation).
- `view_access_attempt` : journal des tentatives et refus.
- `allow_exceptional_entry` : accès exceptionnel.
- `correct_attendance`, `cancel_attendance` : opérations administratives
  auditées.
- `view_attendance_reports`, `export_attendance_reports` : rapports.
- `manage_access_policy` : politique d'établissement.

Les listes et rapports sont bornés aux établissements accessibles. Un
identifiant UUID reçu du frontend ne confère aucun droit. Les ressources
inaccessibles sont généralement présentées comme introuvables.

## Endpoints

Toutes les routes nécessitent une session authentifiée; les mutations exigent
la protection CSRF habituelle de Django.

| Méthode et route | Fonction |
| --- | --- |
| `POST /api/attendance/entry/` | Entrée normale; établissement, client, méthode et clé d'idempotence |
| `POST /api/attendance/exceptional-entry/` | Entrée exceptionnelle avec motif et permission dédiée |
| `POST /api/attendance/exit/` | Sortie d'une présence ouverte |
| `POST /api/attendance/check-access/` | Décision seule, enregistrée comme tentative |
| `GET /api/attendance/` | Historique paginé; filtres établissement, membre, dates, statut, méthode et exception |
| `GET /api/attendance/{uuid}/` | Détail accessible |
| `GET /api/attendance/currently-present/` | Présences ouvertes paginées |
| `GET /api/attendance/member-history/{member_uuid}/` | Historique paginé d'un membre |
| `GET /api/attendance/{uuid}/events/` | Événements d'audit |
| `POST /api/attendance/{uuid}/correct/` | Correction de sortie avec `checked_out_at` et `reason` |
| `POST /api/attendance/{uuid}/cancel/` | Annulation logique avec motif |
| `GET /api/attendance/access-attempts/` | Tentatives paginées et filtrables |
| `GET /api/attendance/access-attempts/denied/` | Tentatives refusées paginées |
| `GET /api/attendance/anomalies/` | Présences dépassant leur durée indicative, paginées |
| `GET /api/attendance/member-search/?establishment_id=…&q=…` | Recherche accueil, résultats minimaux |
| `GET /api/attendance/dashboard/` | Présents, entrées/sorties, refus, exceptions et chiffres par établissement |
| `GET /api/attendance/reports/` | Rapports jour/semaine/mois, durées, taux de refus et comparaison précédente |
| `GET /api/attendance/peak-hours/` | Fréquentation par heure locale |
| `GET /api/attendance/policy/?establishment_id=…` | Lire la politique |
| `PATCH /api/attendance/policy/` | Modifier la politique; corps incluant `establishment_id` |

Les filtres de période utilisent `start_date` et `end_date` au format
`YYYY-MM-DD`; chaque établissement est interprété selon son propre fuseau. Les
listes sont paginées avec le format DRF (`count`, `next`, `previous`,
`results`).

## Exemples

Entrée :

```json
{
  "establishment_id": "UUID-ETABLISSEMENT",
  "client_id": "UUID-MEMBRE",
  "method": "MANUAL",
  "idempotency_key": "accueil-2026-001"
}
```

Le succès renvoie `201` avec `allowed`, `reason`, `message`, `attempt` et
`attendance`. Un refus métier renvoie `403`, un motif précis et `attendance:
null`. Un rejeu identique renvoie `200`.

Sortie :

```json
{
  "establishment_id": "UUID-ETABLISSEMENT",
  "client_id": "UUID-MEMBRE"
}
```

Correction administrative :

```json
{
  "checked_out_at": "2026-06-18T18:30:00+01:00",
  "reason": "Sortie oubliée, vérifiée par le responsable"
}
```

## Politique par défaut

Les entrées multiples sont permises; le délai minimal est nul; les accès
exceptionnels et l'application des heures d'ouverture sont désactivés; un motif
exceptionnel et une sortie sont exigés; une présence de plus de 720 minutes
est signalée. La valeur de durée maximale est indicative : aucune sortie
automatique n'est fabriquée.

## Tests et limites matérielles

Lancer les tests du module et la suite complète depuis `backend/` :

```bash
.venv/bin/python manage.py test attendance --keepdb
.venv/bin/python manage.py test --keepdb
```

Les méthodes `QR_CODE`, `RFID`, `API` et `OTHER` préparent la représentation
des sources d'entrée; aucun lecteur, QR secret, tourniquet ou matériel n'est
simulé. Aucun export CSV/Excel n'est encore exposé; le rapport fournit déjà
des données structurées filtrables pour une évolution ultérieure.
