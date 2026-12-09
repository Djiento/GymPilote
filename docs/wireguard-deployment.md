# WireGuard — déploiement cible

WireGuard est le VPN retenu. Le dépôt ne contient pas de configuration ou de
clés VPN. Ce guide décrit les principes à appliquer lors du déploiement; les
commandes et écrans doivent être vérifiés sur le système réellement retenu.

## Topologie

- Un endpoint central sur le réseau du serveur GymPilote, avec adresse
  publique stable ou DDNS et redirection du seul port UDP WireGuard.
- Un pair distinct par établissement ou routeur distant, avec paire de clés
  indépendante. Ne jamais réutiliser une clé entre sites.
- Sous-réseau tunnel dédié et non chevauchant les LAN des salles.
- `AllowedIPs` minimaux: adresse tunnel du pair et sous-réseau distant
  effectivement nécessaire. Le serveur autorise le pair à joindre le proxy
  HTTPS et les services d’administration prévus; jamais PostgreSQL.
- Le reverse proxy écoute sur les interfaces LAN et WireGuard nécessaires.
  Django/Next/PostgreSQL écoutent sur loopback.

## Cycle de vie des clés

Générer chaque paire sur le pair concerné avec le client officiel. La clé
privée reste sur la machine propriétaire; seule la clé publique est transmise
au central par canal d’administration sûr. Les profils clients contenant la
clé privée ne sont jamais envoyés par courriel non chiffré, ajoutés à Git ou
archivés dans les tickets.

Procédure opératoire:

1. Réserver l’adresse tunnel et documenter le site, l’adresse LAN, le contact,
   la date d’émission et l’empreinte de clé publique.
2. Créer un pair central à portée réseau minimale et un profil client dédié.
3. Transmettre le profil au responsable du site par canal contrôlé; importer
   via l’application WireGuard officielle et tester DNS, HTTPS et accès
   interdit à PostgreSQL.
4. Pour révocation, désactiver immédiatement le pair central, puis retirer le
   profil de l’appareil. En cas de perte/vol, considérer la clé compromise.
5. Pour renouvellement, ajouter et tester une nouvelle paire, basculer le
   client puis retirer l’ancienne; ne pas remplacer silencieusement une clé
   sans période de vérification.
6. Tenir le registre des pairs sans stocker leurs clés privées.

## Réseau et pare-feu

- WAN central: autoriser le port UDP WireGuard seulement, idéalement depuis
  toute source si les IP des sites sont dynamiques, avec surveillance des
  pairs.
- LAN serveur: HTTPS vers Caddy; administration système limitée aux postes
  administratifs.
- VPN: HTTPS vers le proxy et DNS nécessaire; refuser PostgreSQL 5432,
  partages de fichiers non nécessaires et interfaces d’administration non
  autorisées.
- Site distant: autoriser seulement le trafic applicatif vers le central.
- Activer `PersistentKeepalive` seulement lorsque NAT/firewall du site l’exige
  et selon la documentation WireGuard; surveiller le coût réseau.

Ne pas annoncer `0.0.0.0/0` par défaut: le besoin est un tunnel d’accès à
l’installation, pas un tunnel Internet complet. Ne pas accepter des plages
`AllowedIPs` larges non justifiées.

## Diagnostic

1. Vérifier Internet et résolution DNS au central/site.
2. Vérifier l’état du tunnel, handshake récent et compteurs RX/TX sans
   afficher ni copier la clé privée.
3. Vérifier les règles pare-feu UDP, l’adresse endpoint et l’horloge.
4. Vérifier les routes et l’absence de sous-réseaux LAN en conflit.
5. Tester l’HTTPS du proxy par son nom attendu, puis le service de santé.
6. Confirmer que 5432 est inaccessible depuis le peer.
7. Ne pas demander l’export d’un profil complet dans un ticket de support.

La version Windows officielle nécessite une installation et des privilèges
administratifs. Les sites sans routeur gérant un tunnel devront installer un
client sur chaque terminal nécessaire. Tester veille, redémarrage, changement
d’adresse WAN et perte de connexion sur Windows avant déploiement commercial.

Source: [installation officielle WireGuard](https://www.wireguard.com/install/)
et [client WireGuard Windows](https://github.com/WireGuard/wireguard-windows).
