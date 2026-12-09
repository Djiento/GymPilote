# Runbook — diagnostic d’un établissement distant

1. Confirmer qu’un site local au serveur central accède à GymPilote en HTTPS.
   Si non, diagnostiquer le serveur central avant le VPN.
2. Au site distant, confirmer réseau local, routeur, DNS et accès Internet.
3. Vérifier l’état WireGuard et l’heure du dernier handshake côté client et
   central; ne pas partager le fichier de tunnel.
4. Vérifier endpoint public, UDP autorisé, route du sous-réseau du site et
   plages LAN non chevauchantes.
5. Tester HTTPS au nom prévu. Vérifier DNS interne et autorité de certificat
   approuvée; ne pas désactiver la vérification TLS comme contournement.
6. Tester que le tunnel ne donne pas accès à PostgreSQL 5432 ni à des partages
   non prévus.
7. Si pair perdu/compromis, révoquer la clé publique immédiatement et créer
   une nouvelle identité après rétablissement du site.
8. Consigner la panne sans clés, cookies, mots de passe ou données client.

En perte d’Internet du site distant, le logiciel local de GymPilote ne possède
pas de base autonome synchronisée: l’accès central est indisponible jusqu’au
rétablissement du tunnel.
