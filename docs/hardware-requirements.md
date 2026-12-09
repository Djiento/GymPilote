# Dimensionnement indicatif

Les chiffres ci-dessous sont des points de départ à mesurer sur l’usage réel.
Le dépôt ne contient pas de benchmark de charge ni de profil de volume client;
ce ne sont donc pas des garanties de capacité.

| Profil | Configuration initiale indicative | Usage cible |
|---|---|---|
| Petite salle | CPU 4 cœurs récent, 16 Go RAM, SSD NVMe 500 Go, UPS | Quelques postes, usage léger, rapports courants |
| Plusieurs salles sur même site | 6–8 cœurs, 32 Go RAM, SSD 1 To, stockage backup distinct, UPS | Davantage d’utilisateurs simultanés et médias |
| Plusieurs sites distants | 8+ cœurs, 32–64 Go RAM, SSD 1–2 To selon médias, UPS, routeur VPN fiable | Plusieurs sites, trafic WAN et besoin de reprise |

Dimensionner stockage avec estimation du nombre de clients, photos,
pièces jointes, croissance annuelle, rétention de sauvegarde et marge libre.
Un RAID ou miroir de disque aide la disponibilité locale mais n’est pas une
sauvegarde. Un onduleur doit protéger serveur, switch et routeur; tester son
arrêt contrôlé.

## Réseau

- LAN Ethernet filaire pour serveur, caisse et bornes sensibles; Wi-Fi
  uniquement si couverture et séparation réseau sont maîtrisées.
- Lien local stable pour que les postes atteignent le serveur; Internet n’est
  pas requis pour le LAN principal.
- Sites distants: débit montant central, latence, pertes, IP/endpoint et
  capacité routeur WireGuard sont à tester. Le WAN est requis pour le tunnel.
- Réseau invité isolé des postes de gestion et du serveur.

Avant vente, réaliser un test de charge représentatif (utilisateurs,
transactions, recherches, rapports, médias) et un essai de panne/restauration.
Consigner CPU, RAM, latence et durée. Augmenter stockage et rétention selon
mesures, pas uniquement le nombre de salles.
