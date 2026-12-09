# Architecture réseau

Les dessins ci-dessous décrivent la cible. Les ports upstream du proxy sont
internes et ne doivent pas être ouverts aux postes clients.

## A — Une salle

```mermaid
flowchart LR
  PC1[Poste accueil] -->|HTTPS LAN| Proxy[Caddy serveur]
  PC2[Poste coach] -->|HTTPS LAN| Proxy
  Proxy --> Next[Next.js futur]
  Proxy --> Django[Django / Waitress]
  Django --> DB[(PostgreSQL local)]
```

## B — Plusieurs salles sur un même site

```mermaid
flowchart LR
  LAN1[Postes salle A] --> SW[LAN privé / VLAN]
  LAN2[Postes salle B] --> SW
  SW --> FW[Pare-feu local]
  FW --> Proxy[Serveur central / reverse proxy]
  Proxy --> Django[Django]
  Django --> DB[(Base unique propriétaire)]
  Django --> Media[(Médias)]
```

Utiliser une IP réservée ou réservation DHCP pour le serveur, DNS local stable
et VLAN/pare-feu selon le matériel. Le serveur et les clients doivent avoir
une heure système cohérente; conserver un accès administrateur local même si
le routeur ou Internet tombe.

## C — Établissements distants

```mermaid
flowchart LR
  WAN((Internet))
  Branch[Routeur ou PC site distant]
  Central[Routeur/serveur VPN central]
  Proxy[Reverse proxy HTTPS]
  App[Django + Next]
  DB[(PostgreSQL central)]
  Branch -->|WireGuard UDP| WAN --> Central
  Central -->|filtrage réseau| Proxy
  Proxy --> App --> DB
```

Le pair distant n’a accès qu’au DNS/service HTTPS nécessaire au proxy. Aucun
client distant ne se connecte à PostgreSQL. Si les postes d’un établissement
doivent tous utiliser GymPilote, le tunnel doit être établi sur un routeur
capable de router le LAN, ou chaque poste doit avoir son propre pair; le choix
est à confirmer selon le réseau du site.

## D — Perte Internet

```mermaid
flowchart TD
  Internet[Internet indisponible]
  LAN[LAN principal opérationnel]
  Core[Django + PostgreSQL central]
  Remote[Site distant: tunnel indisponible]
  Ext[SMS / WhatsApp / paiements externes indisponibles]
  LAN --> Core
  Internet -. pas nécessaire .-> LAN
  Internet -. coupure .-> Remote
  Internet -. coupure .-> Ext
```

Le LAN et les fonctions locales restent accessibles tant que le serveur, le
switch et l’alimentation fonctionnent. Le site distant ne dispose pas d’une
base locale synchronisée et perd l’accès au serveur central. Les fournisseurs
externes sont temporairement indisponibles; leur reprise dépend du worker et
du comportement du fournisseur. Prévoir onduleur au serveur, routeur et switch,
et tests de reprise après rétablissement.

## Sécurité

Autoriser le trafic HTTPS du LAN/VPN vers le proxy; limiter les interfaces
d’administration. L’interface PostgreSQL reste loopback uniquement. Sur le
WAN, ne rediriger vers le serveur que le port UDP WireGuard; ne publier ni
443 directement vers l’application sans décision d’exploitation, ni 5432.
Éviter les chevauchements d’adresses LAN des sites distants, qui casseraient le
routage VPN.
