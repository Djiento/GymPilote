# Paiements, caisse et dépenses

## Règles d'enregistrement

Les paiements commencent en `PENDING`; ils ne deviennent des recettes qu'après
confirmation explicite. Les moyens intégrés sont initialisés par migration et
peuvent être désactivés pour chaque établissement. Les références
d'idempotence et de transaction fournisseur sont uniques dans leur périmètre.
Les données de carte sensibles (numéro complet, CVV et PIN) ne sont pas
modélisées.

Les devises acceptées proviennent de `establishments.CURRENCY_CHOICES`. Un
paiement ou une dépense doit utiliser la devise opérationnelle de
l'établissement; les caisses appliquent la même règle. Aucun calcul ne mélange
les devises.

## Abonnements et remboursements

Les versements peuvent être affectés à une souscription sans modifier
`amount_due`. Seuls les montants confirmés sont pris en compte. Par défaut,
l'activation attend le paiement intégral. Le propriétaire ou un responsable
autorisé peut activer explicitement l'acompte dans
`/api/financial-settings/`; la souscription s'active seulement lorsque le seuil
configuré est atteint.

Les remboursements sont initiés puis confirmés. Leur cumul est plafonné au
montant d'origine confirmé. Une confirmation met à jour le statut financier
du paiement et conserve le paiement et son reçu; elle ne suspend pas
automatiquement la souscription.

## Sessions et registre de caisse

Une caisse ne peut avoir qu'une session ouverte. Le fonds initial, les
encaissements espèces, les remboursements espèces, les dépenses espèces et les
mouvements manuels sont consignés comme mouvements append-only. Les moyens
non-espèces ne créent pas de mouvement physique.

La clôture calcule les entrées, sorties, solde théorique et écart à partir du
registre. Le solde théorique n'est jamais fourni par le client. Tout écart
nécessite un commentaire par défaut. Une réouverture requiert une permission
dédiée et un motif; la clôture historique demeure conservée.

## Dépenses et justificatifs

Chaque organisation reçoit des catégories initiales qu'elle peut compléter.
Une dépense est modifiable en brouillon, puis doit être approuvée avant
paiement. Seules les dépenses payées sont comptabilisées. Les pièces jointes
acceptent PDF, JPEG et PNG, après vérification de taille (10 Mo maximum),
d'extension et de signature de contenu. Leur téléchargement passe par un
endpoint authentifié et autorisé.

## Reçus et rapports

Un reçu est créé à la confirmation et conserve un snapshot des informations
commerciales et client. Le PDF utilise les données du snapshot, pas les
informations courantes de l'organisation. Une seconde impression ajoute la
mention DUPLICATA et un événement d'impression. Le document est un justificatif
de paiement, pas une facture fiscale certifiée.

Le tableau de bord distingue recettes confirmées, remboursements, dépenses
payées, paiements en attente et soldes de souscription. Les totaux sont groupés
par devise. Le solde net des opérations n'est pas présenté comme un bénéfice.
Les périodes prédéfinies et personnalisées sont décrites dans
[`api.md`](./api.md).

## Permissions

Les opérations métier passent par les services de `finance.services`; les
endpoints ne permettent pas de modifier directement les statuts financiers.
Les consultations et actions sont limitées aux établissements autorisés.
`CASHIER` peut gérer les paiements et opérations de caisse, mais ne reçoit pas
les permissions de rapport, de validation de dépenses ou de confirmation de
remboursements. Les événements d'audit sont append-only et consultables avec
`view_financial_audit`.

## Migration et tests

Les migrations `finance.0001_initial`, `0002` et `0003` ajoutent les tables,
permissions et contraintes de sécurité sans modifier les tables historiques.
Leur application est contrôlée par Django; elles ne nécessitent ni
réinitialisation de la base ni `--fake`.

Depuis `backend/` :

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test finance
```
