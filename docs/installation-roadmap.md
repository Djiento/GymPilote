# Feuille de route de l’installation

## État présent

La base technique et le backend existent; l’installateur `.exe`, le client
Next.js, le reverse proxy de production, les services Windows, la planification
des commandes, la sauvegarde automatisée et WireGuard client ne sont pas
livrés. Cette feuille de route ne prétend pas que le client final peut déjà
installer le logiciel.

## Lots recommandés

1. **Cadrage Windows** — versions Windows supportées, architecture x64,
   localisation, droits, ports, politique TLS local, RPO/RTO et stockage médias.
2. **Prototype de services** — installer PostgreSQL, Waitress, worker et
   reverse proxy sur VM Windows propre; faire démarrer/arrêter, journaliser et
   tester une mise à jour. Tester permissions et redémarrages.
3. **Contrat frontend** — développer séparément l’application Next.js, son
   output standalone, son runtime Node emballé et ses routes same-origin.
4. **Packaging reproductible** — CI Windows, dépendances épinglées, manifeste
   SBOM/hash, scan antivirus, signatures, archivage de release et tests
   d’installation/réparation/désinstallation.
5. **Installateur alpha** — Inno Setup ou technologie retenue; élévation
   explicite, création ProgramData/ACL, installation prérequis, configuration
   secrète, services, migrations et health check.
6. **Sauvegarde/restauration** — automatiser dump et médias, rétention,
   chiffrement support, test restauration à froid et runbook opérateur.
7. **Réseau et distant** — test Caddy/TLS sur LAN, WireGuard par site,
   révocation, pare-feu, conflits d’adresses et perte Internet.
8. **Pilote client** — environnement isolé, données de test seulement, critères
   d’acceptation, mesure charge, panne alimentation/réseau, support et
   désinstallation avec préservation données.
9. **Release** — validation juridique des redistributions et licences, code
   signé, procédure de mise à jour hors ligne, politique de support et
   cycle de versions.

## Conditions de sortie avant un `.exe` client

- Aucun secret par défaut; création initiale administrateur sûre.
- Installation et mise à jour répétables sur VM Windows propre.
- Services redémarrent après reboot et panne de dépendance.
- PostgreSQL non joignable depuis LAN/WAN/VPN clients.
- Backup complet réellement restauré avec médias.
- Désinstallation conserve les données par défaut et explique les emplacements.
- Test d’upgrade avec migration et retour arrière documenté.
- Pas de dépendance manuelle à Docker, Python, Node ou PostgreSQL côté
  utilisateur final.
