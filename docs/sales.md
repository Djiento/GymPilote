# Phase 8 — Ventes

Les ventes utilisent les stocks par établissement et les méthodes de paiement du module Finance.

## États

`DRAFT → PENDING_PAYMENT → FINALIZED`, ou `CANCELLED`. Les retours utilisent `PENDING → APPROVED/REFUNDED`.

## Paiement

- Aucun paiement Finance n'est contourné.
- Les paiements en espèces exigent une session de caisse ouverte.
- Une vente n'est finalisée qu'après confirmation du paiement lorsque le paiement existe.
- Une vente sans adhérent reste possible sans liaison Finance; pour un paiement enregistré, l'adhérent est obligatoire.
- La sortie de stock est atomique avec la vente finalisée.

## Reçu

`GET /api/sales/sales/{uuid}/ticket/` retourne les données structurées nécessaires à l'impression frontend.
