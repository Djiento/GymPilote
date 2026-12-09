# Journaux, supervision et maintenance

## État du code

Le code utilise des loggers Python, notamment pour les livraisons de
notifications, mais `config/settings.py` ne définit pas de configuration
`LOGGING` applicative ni de rotation de fichiers. Django peut émettre via la
configuration standard vers console/stderr. La rotation, durée de conservation,
alertes et endpoint de santé opérationnel restent à mettre en place avant le
déploiement client.

## Configuration cible

- Séparer journaux Django, PostgreSQL, Caddy, services Windows, worker et
  installateur; ajouter horodatage, niveau, version et identifiant de requête
  non sensible.
- Capturer stdout/stderr par service manager ou utiliser un handler tournant;
  plafonner taille et rétention selon le stockage du site.
- Éviter email, téléphone, adresse, contenu SMS, corps de requête, mot de
  passe, cookie, CSRF, `SECRET_KEY`, jetons fournisseur, clé WireGuard et URL
  contenant des secrets.
- Restreindre ACL des journaux. Nettoyer les exports de diagnostic avant
  transmission au support.
- Ajouter des checks planifiés: service actif, PostgreSQL répond sur loopback,
  endpoint HTTP local, espace libre, âge du dernier backup, état worker et
  handshake VPN des sites distants.

## Runbook de premier diagnostic

1. Noter heure locale, site, version, opérateur et effet métier observé.
2. Vérifier alimentation/UPS, Windows Event Viewer, espace disque et heure.
3. Vérifier services PostgreSQL, Django, Caddy et worker; éviter de redémarrer
   PostgreSQL pendant une écriture ou récupération sans examiner les logs.
4. Depuis le serveur: tester PostgreSQL sur loopback, puis endpoint santé
   Django à l’upstream local, puis HTTPS via Caddy.
5. Depuis le poste: vérifier DNS/IP du serveur, pare-feu et certificat HTTPS.
6. Pour site distant, vérifier tunnel et routes WireGuard avant l’application.
7. Capturer seulement les extraits expurgés pertinents; escalader les
   erreurs financières ou de migration avant toute réparation manuelle.

`process_notifications` tourne en commande ponctuelle ou `--loop`. Le service
doit être supervisé et ses logs vérifiés; il n’existe pas de monitoring
intégré. `sync_subscription_statuses` doit être planifiée, par exemple via
Task Scheduler, après tests de fréquence et de comportement. Aucun intervalle
de production n’est actuellement garanti.

## Maintenance distante

L’assistance distante n’implique pas l’hébergement des données chez le
développeur. Accès temporaire nominatif, autorisation client, VPN WireGuard,
plage horaire et journal d’intervention sont requis. Utiliser des comptes
limités et révoquer l’accès à la fin. Ne jamais ouvrir RDP, PostgreSQL ou
l’administration Django directement à Internet.
